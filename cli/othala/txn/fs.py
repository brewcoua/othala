"""Confined filesystem operations used by the transaction runner."""

import errno
import hashlib
import os
import secrets
import shutil
import stat
from collections import deque
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path
from typing import IO

from ..paths import Paths, display_path

# The one root outside the user's own directories; tests point it at a temporary tree.
ETC = "/etc"
# Top-level directories under $HOME that tools expect mode 0700 on.
_PRIVATE_HOME_DIRS = frozenset({".gnupg"})


def show_path(path: Path, home: str | None = None) -> str:
    if home is not None and path.is_relative_to(home):
        relative = path.relative_to(home)
        return f"~/{display_path(str(relative))}" if relative.parts else "~"
    return display_path(str(path))


class _ContextError(OSError):
    def __str__(self) -> str:
        return self.strerror or super().__str__()


@contextmanager
def io_context(operation: str, path: Path) -> Generator[None, None, None]:
    try:
        yield
    except _ContextError:
        raise
    except OSError as error:
        detail = (
            f"{error.strerror} (os error {error.errno})"
            if error.errno is not None
            else str(error)
        )
        raise _ContextError(
            error.errno, f"{operation} {show_path(path)}: {detail}"
        ) from error


@dataclass(frozen=True)
class Loc:
    root: str
    rel: str

    @classmethod
    def parse(cls, value: object, *, allow_root: bool = False) -> "Loc":
        match value:
            case {"root": str(root), "rel": str(rel)} if (
                root
                in (
                    "home",
                    "repo",
                    "state",
                    "config",
                    "data",
                    "cache",
                    "etc",
                    "plasma_themes",
                    "plasma_colors",
                )
                and "\0" not in rel
                and (
                    (not rel and allow_root)
                    or not any(part in ("", ".", "..") for part in rel.split("/"))
                )
            ):
                rel.encode("utf-8")
                return cls(root, rel)
            case _:
                raise ValueError(f"invalid writable location: {value!r}")

    def parent(self) -> "Loc | None":
        parent, sep, _ = self.rel.rpartition("/")
        return Loc(self.root, parent) if sep else None

    def wire(self) -> dict[str, str]:
        return {"root": self.root, "rel": self.rel}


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
    # Transaction operations open parents with O_PATH (including execute-only directories).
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


@contextmanager
def _file(parent: int, name: str) -> Generator[BufferedReader, None, None]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with open(fd, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", name)
        yield file


class TxnFs:
    def __init__(self, paths: Paths):
        self.paths = paths

    def _base(self, loc: Loc) -> Path:
        # The checkout is `paths.root`; every other root is a field of the same name.
        if loc.root == "etc":
            return Path(ETC)
        if loc.root == "plasma_themes":
            return Path(self.paths.data).parent / "plasma/look-and-feel"
        if loc.root == "plasma_colors":
            return Path(self.paths.data).parent / "color-schemes"
        return Path(
            self.paths.root if loc.root == "repo" else getattr(self.paths, loc.root)
        )

    def _path(self, loc: Loc) -> Path:
        return self._base(loc) / loc.rel

    def abs(self, loc: Loc) -> str:
        return str(self._path(loc))

    def locate(self, path: str) -> Loc | None:
        """The most specific root an absolute path falls under, as Rust's `locate`."""
        best: tuple[int, Loc] | None = None
        target = Path(os.path.normpath(path)) if path.startswith("/") else None
        if target is None:
            return None
        for root in ("home", "repo", "state", "cache", "config", "data", "etc"):
            base = Path(self.abs(Loc(root, "")))
            if target == base or base in target.parents:
                depth = len(base.parts)
                if best is None or depth > best[0]:
                    rel = "/".join(target.parts[depth:])
                    best = (depth, Loc(root, rel))
        return best[1] if best else None

    def exists(self, loc: Loc) -> bool:
        return self.lstat(loc) is not None

    def listdir(self, loc: Loc) -> list[str]:
        with io_context("reading directory", self._path(loc)):
            if not loc.rel:
                return sorted(os.listdir(self._path(loc)))
            with self._parent(loc) as (parent, name):
                fd = os.open(
                    name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent
                )
                try:
                    return sorted(os.listdir(fd))
                finally:
                    os.close(fd)

    def walk(self, loc: Loc) -> list[tuple[Loc, os.stat_result]]:
        """Every path below `loc`, without following symlinks, sorted by path."""
        out: list[tuple[Loc, os.stat_result]] = []
        stack = [loc]
        while stack:
            directory = stack.pop()
            for name in self.listdir(directory):
                child = Loc(
                    loc.root, f"{directory.rel}/{name}" if directory.rel else name
                )
                meta = self.lstat(child)
                if meta is None:
                    continue
                if stat.S_ISDIR(meta.st_mode):
                    stack.append(child)
                out.append((child, meta))
        out.sort(key=lambda item: item[0].rel)
        return out

    def remove_tree(self, loc: Loc, roots: tuple[str, ...], *, depth: int = 0) -> None:
        """Remove a tree othala made; refuses roots outside `roots` or a path too shallow."""
        if (
            loc.root not in roots
            or len(loc.rel.split("/")) < max(depth, 1)
            or not loc.rel
        ):
            raise OSError(f"refusing to remove the tree {self.abs(loc)}")
        with io_context("removing", self._path(loc)):
            try:
                with self._parent(loc) as (parent, name):
                    shutil.rmtree(name, dir_fd=parent)
            except FileNotFoundError:
                pass

    def write_stream(
        self,
        loc: Loc,
        reader: IO[bytes],
        cap: int,
        mode: int,
        accept: Callable[[str, int], None],
        algorithm: str = "sha256",
    ) -> str:
        """Stream `reader` into `loc` atomically, hashing as it goes; `accept(digest, size)` may veto."""
        digest = hashlib.new(algorithm)
        with (
            io_context("writing", self._path(loc)),
            self._parent(loc) as (parent, name),
        ):
            temporary = f".{name}.part-{os.getpid()}-{secrets.token_hex(4)}"
            fd = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode, dir_fd=parent
            )
            try:
                total = 0
                with os.fdopen(fd, "wb") as file:
                    while chunk := reader.read(64 * 1024):
                        total += len(chunk)
                        if total > cap:
                            raise OSError(f"larger than the {cap} bytes allowed")
                        digest.update(chunk)
                        file.write(chunk)
                    os.fchmod(file.fileno(), mode)
                    file.flush()
                    os.fsync(file.fileno())
                accept(digest.hexdigest(), total)
                os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
            except BaseException:
                with suppress(OSError):
                    os.unlink(temporary, dir_fd=parent)
                raise
        return digest.hexdigest()

    def show(self, loc: Loc) -> str:
        return show_path(self._path(loc), self.paths.home)

    @contextmanager
    def _parent(
        self, loc: Loc, *, create: int | None = None
    ) -> Generator[tuple[int, str], None, None]:
        root = self._base(loc)
        if create is not None and loc.root not in ("home", "repo", "etc"):
            mkdirs(root, 0o700 if loc.root == "state" else 0o755)

        *parents, name = loc.rel.split("/")
        remaining = deque(parents)
        private = (
            loc.root == "home" and bool(parents) and parents[0] in _PRIVATE_HOME_DIRS
        )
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
                if create is not None:
                    with suppress(FileExistsError):
                        os.mkdir(part, 0o700 if private else create, dir_fd=stack[-1])
                try:
                    directory = os.open(part, flags | os.O_NOFOLLOW, dir_fd=stack[-1])
                except NotADirectoryError as error:
                    if create is not None:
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
        with io_context("inspecting", self._path(loc)):
            try:
                with self._parent(loc) as (parent, name):
                    return os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                return None

    def readlink(self, loc: Loc) -> str | None:
        with io_context("reading link", self._path(loc)):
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
        with (
            io_context("reading", self._path(loc)),
            self._parent(loc) as (parent, name),
            _file(parent, name) as file,
        ):
            return file.read(limit)

    def sha256(self, loc: Loc, algorithm: str = "sha256") -> str | None:
        try:
            with self._parent(loc) as (parent, name), _file(parent, name) as file:
                return hashlib.file_digest(file, algorithm).hexdigest()
        except FileNotFoundError:
            return None

    def directory_target(self, loc: Loc) -> bool:
        # Treat the final component as a parent to follow it under the same root.
        with suppress(OSError), self._parent(Loc(loc.root, f"{loc.rel}/.")):
            return True
        return False

    def make_parents(self, loc: Loc, mode: int = 0o755) -> None:
        with self._parent(loc, create=mode):
            pass

    def mkdir(self, loc: Loc, mode: int = 0o755) -> None:
        with self._parent(loc, create=mode) as (parent, name):
            try:
                os.mkdir(name, mode, dir_fd=parent)
            except FileExistsError:
                if not stat.S_ISDIR(
                    os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode
                ):
                    raise

    def unlink(self, loc: Loc) -> None:
        with (
            io_context("removing", self._path(loc)),
            self._parent(loc) as (parent, name),
        ):
            os.unlink(name, dir_fd=parent)

    def remove_made(self, made: list[Loc]) -> None:
        for loc in reversed(made):
            meta = self.lstat(loc)
            if meta is not None and stat.S_ISDIR(meta.st_mode):
                self.remove_empty_dir(loc)

    def remove_empty_dir(self, loc: Loc) -> bool:
        with self._parent(loc) as (parent, name):
            fd = os.open(
                name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent
            )
            try:
                if os.listdir(fd):
                    return False
                os.rmdir(name, dir_fd=parent)
                return True
            finally:
                os.close(fd)

    def write_file(
        self, loc: Loc, data: bytes, mode: int, *, parents_mode: int = 0o755
    ) -> None:
        with (
            io_context("writing", self._path(loc)),
            self._parent(loc, create=parents_mode) as (parent, name),
        ):
            write_atomic(parent, name, data, mode)

    def symlink(self, loc: Loc, target: str, *, replace: bool = False) -> None:
        with self._parent(loc, create=0o755 if replace else None) as (parent, name):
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
                    with _file(src_fd, src) as file:
                        write_atomic(
                            dst_fd, dst, file.read(), stat.S_IMODE(meta.st_mode)
                        )
                else:
                    raise OSError(
                        errno.EXDEV, "cannot move across filesystems", self.show(source)
                    ) from None
                os.unlink(src, dir_fd=src_fd)
