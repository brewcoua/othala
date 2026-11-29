"""Confined filesystem operations used by transaction recovery."""

import errno
import os
import secrets
import stat
from collections import deque
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from .paths import Paths, display_path


@dataclass(frozen=True)
class Loc:
    root: str
    rel: str

    @classmethod
    def parse(cls, value: object) -> "Loc":
        match value:
            case {"root": str(root), "rel": str(rel)} if (
                root in ("home", "state", "config", "data", "cache")
                and "\0" not in rel
                and not any(part in ("", ".", "..") for part in rel.split("/"))
            ):
                return cls(root, rel)
            case _:
                raise ValueError(f"invalid writable location: {value!r}")


def mkdirs(path: Path, mode: int) -> None:
    # Unlike Path.mkdir(parents=True), Rust applies the mode to missing parents too.
    try:
        path.mkdir(mode=mode, exist_ok=True)
    except FileNotFoundError:
        mkdirs(path.parent, mode)
        path.mkdir(mode=mode, exist_ok=True)


def write_atomic(parent: int, name: str, data: bytes, mode: int) -> None:
    temporary = f".{name}.othala-{secrets.token_hex(8)}"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode, dir_fd=parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
        os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary, dir_fd=parent)
        raise
    # Recovery opens parents with O_PATH (including execute-only directories).
    fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=parent)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _target_parts(path: str) -> tuple[str, list[str]]:
    # Rust Path equality ignores redundant separators and interior "." components.
    prefix = "/" if path.startswith("/") else ""
    if path == "." or path.startswith("./"):
        prefix = "."
    return prefix, [part for part in path.split("/") if part not in ("", ".")]


def same_target(actual: str | None, expected: str) -> bool:
    return actual is not None and _target_parts(actual) == _target_parts(expected)


def _read_file(parent: int, name: str, limit: int = -1) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", name)
        return file.read(limit)


class RecoveryFs:
    def __init__(self, paths: Paths):
        self.paths = paths

    def show(self, loc: Loc) -> str:
        path = Path(getattr(self.paths, loc.root)) / loc.rel
        if path.is_relative_to(self.paths.home):
            return f"~/{display_path(str(path.relative_to(self.paths.home)))}"
        return display_path(str(path))

    @contextmanager
    def _parent(
        self, loc: Loc, *, create: bool = False
    ) -> Generator[tuple[int, str], None, None]:
        root = Path(getattr(self.paths, loc.root))
        if create and loc.root != "home":
            mkdirs(root, 0o700 if loc.root == "state" else 0o755)

        *parents, name = loc.rel.split("/")
        remaining = deque(parents)
        flags = os.O_DIRECTORY | os.O_PATH
        stack = [os.open(root, flags)]
        followed = 0
        try:
            while remaining:
                part = remaining.popleft()
                if part in ("", "."):
                    continue
                if part == "..":
                    if len(stack) == 1:
                        raise OSError(
                            errno.EXDEV, "path escapes its root", self.show(loc)
                        )
                    os.close(stack.pop())
                    continue
                if create:
                    with suppress(FileExistsError):
                        os.mkdir(part, 0o755, dir_fd=stack[-1])
                try:
                    directory = os.open(part, flags | os.O_NOFOLLOW, dir_fd=stack[-1])
                except NotADirectoryError as error:
                    if create:
                        raise  # Rust's create_dir_all requires real directories.
                    try:
                        target = os.readlink(part, dir_fd=stack[-1])
                    except OSError as read_error:
                        if read_error.errno == errno.EINVAL:
                            raise error from None
                        raise
                    if target.startswith("/"):
                        raise OSError(
                            errno.EXDEV, "path escapes its root", self.show(loc)
                        ) from None
                    followed += 1
                    if followed > 40:
                        raise OSError(
                            errno.ELOOP, os.strerror(errno.ELOOP), self.show(loc)
                        )
                    remaining.extendleft(reversed(target.split("/")))
                else:
                    stack.append(directory)
            yield stack[-1], name
        finally:
            for fd in reversed(stack):
                os.close(fd)

    def lstat(self, loc: Loc) -> os.stat_result | None:
        try:
            with self._parent(loc) as (parent, name):
                return os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def readlink(self, loc: Loc) -> str | None:
        try:
            with self._parent(loc) as (parent, name):
                return os.readlink(name, dir_fd=parent)
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno == errno.EINVAL:
                return None
            raise

    def read_file(self, loc: Loc, limit: int = -1) -> bytes:
        with self._parent(loc) as (parent, name):
            return _read_file(parent, name, limit)

    def make_parents(self, loc: Loc) -> None:
        with self._parent(loc, create=True):
            pass

    def mkdir(self, loc: Loc) -> None:
        with self._parent(loc, create=True) as (parent, name):
            os.mkdir(name, 0o755, dir_fd=parent)

    def unlink(self, loc: Loc) -> None:
        with self._parent(loc) as (parent, name):
            os.unlink(name, dir_fd=parent)

    def remove_made(self, made: list[Loc]) -> None:
        for loc in reversed(made):
            meta = self.lstat(loc)
            if meta is None or not stat.S_ISDIR(meta.st_mode):
                continue
            with self._parent(loc) as (parent, name):
                fd = os.open(
                    name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent
                )
                try:
                    if not os.listdir(fd):
                        os.rmdir(name, dir_fd=parent)
                finally:
                    os.close(fd)

    def write_file(self, loc: Loc, data: bytes, mode: int) -> None:
        with self._parent(loc, create=True) as (parent, name):
            write_atomic(parent, name, data, mode)

    def symlink(self, loc: Loc, target: str, *, replace: bool = False) -> None:
        with self._parent(loc, create=replace) as (parent, name):
            if not replace:
                os.symlink(target, name, dir_fd=parent)
                return
            temporary = f".{name}.othala-{secrets.token_hex(8)}"
            os.symlink(target, temporary, dir_fd=parent)
            try:
                os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
            except BaseException:
                with suppress(OSError):
                    os.unlink(temporary, dir_fd=parent)
                raise

    def rename(self, source: Loc, dest: Loc) -> None:
        with (
            self._parent(source) as (src_fd, src),
            self._parent(dest) as (dst_fd, dst),
        ):
            try:
                os.rename(src, dst, src_dir_fd=src_fd, dst_dir_fd=dst_fd)
            except OSError as error:
                if error.errno != errno.EXDEV:
                    raise
                meta = os.stat(src, dir_fd=src_fd, follow_symlinks=False)
                if stat.S_ISLNK(meta.st_mode):
                    os.symlink(os.readlink(src, dir_fd=src_fd), dst, dir_fd=dst_fd)
                elif stat.S_ISREG(meta.st_mode):
                    write_atomic(
                        dst_fd, dst, _read_file(src_fd, src), stat.S_IMODE(meta.st_mode)
                    )
                else:
                    raise OSError(
                        errno.EXDEV, "cannot move across filesystems", self.show(source)
                    ) from None
                os.unlink(src, dir_fd=src_fd)
