"""Read theme inputs below their Rust filesystem roots."""

import errno
import os
import stat
from collections import deque
from contextlib import ExitStack, contextmanager
from os.path import isabs, join

from ..paths import PathError, display_path


class ThemeError(PathError):
    """A theme input could not be read."""


class UsageError(ThemeError):
    """A mistake in the arguments the parser could not catch; it exits 2."""


def shown(root: str, relative: str) -> str:
    return display_path(join(root, relative))


@contextmanager
def _rooted_open(
    root: str, relative: str, flags: int, action: str, *, required=False, follow=True
):
    with ExitStack() as fds:
        try:
            fd = os.open(root, os.O_PATH | os.O_DIRECTORY)
        except OSError as error:
            if isinstance(error, FileNotFoundError) and not required:
                yield None
                return
            raise ThemeError(
                f"opening {display_path(root)}: {error.strerror} (os error {error.errno})"
            ) from error
        fds.callback(os.close, fd)

        try:
            target = _open_relative(fd, relative, flags, fds, follow=follow)
            yield target
        except OSError as error:
            raise ThemeError(
                f"{action} {shown(root, relative)}: {error.strerror} (os error {error.errno})"
            ) from error
        except ThemeError as error:
            raise ThemeError(f"{action} {shown(root, relative)}: {error}") from error


def _open_relative(
    root: int, relative: str, flags: int, fds: ExitStack, *, follow: bool
) -> int | None:
    # Walk from opened directories, so a symlink cannot change the destination
    # between checking it and opening it. Final O_PATH|O_NOFOLLOW is lstat.
    parents = [root]
    parts = deque(relative.split("/"))
    links = 0
    while True:
        part = parts.popleft() or "."
        if part == "..":
            if len(parents) == 1:
                raise ThemeError("a path led outside of the filesystem")
            parents.pop()
            part = "."
        if part == "." and parts:
            continue

        mode = os.O_PATH | os.O_DIRECTORY if parts else flags
        try:
            fd = os.open(part, mode | os.O_NOFOLLOW, dir_fd=parents[-1])
            fds.callback(os.close, fd)
            if follow and mode == os.O_PATH and stat.S_ISLNK(os.fstat(fd).st_mode):
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP))
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno not in (errno.ELOOP, errno.ENOTDIR):
                raise
            try:
                target = os.readlink(part, dir_fd=parents[-1])
            except OSError as link_error:
                if link_error.errno == errno.EINVAL:
                    raise error from None
                raise
            if isabs(target):
                raise ThemeError("a path led outside of the filesystem") from None
            links += 1
            if links > 40:
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP)) from None
            parts.extendleft(reversed(target.split("/")))
            continue
        if not parts:
            return fd
        parents.append(fd)


def exists(root: str, relative: str, *, required=False) -> bool:
    with _rooted_open(
        root, relative, os.O_PATH, "inspecting", required=required, follow=False
    ) as fd:
        return fd is not None


def is_file(root: str, relative: str) -> bool:
    with _rooted_open(root, relative, os.O_PATH, "inspecting", required=True) as fd:
        return fd is not None and stat.S_ISREG(os.fstat(fd).st_mode)


def names(root: str, relative: str, *, required=False) -> list[str]:
    flags = os.O_RDONLY | os.O_DIRECTORY
    with _rooted_open(root, relative, flags, "listing", required=required) as fd:
        entries = [] if fd is None else os.listdir(fd)
    for name in entries:
        if os.fsencode(name) != display_path(name).encode():
            raise ThemeError(
                f"{shown(root, relative)}: file name is not UTF-8: {display_path(name)}"
            )
    return sorted(entries)


def read(root: str, relative: str, *, required=False) -> str | None:
    with _rooted_open(root, relative, os.O_RDONLY, "reading", required=required) as fd:
        if fd is None:
            return None
        with open(fd, "rb", closefd=False) as source:
            data = source.read()
    try:
        return data.decode()
    except UnicodeDecodeError as error:
        if error.reason == "unexpected end of data":
            reason = "incomplete utf-8 byte sequence"
        else:
            reason = f"invalid utf-8 sequence of {error.end - error.start} bytes"
        raise ThemeError(
            f"decoding UTF-8 in {shown(root, relative)}: {reason} from index {error.start}"
        ) from error


def metadata(root: str, relative: str) -> os.stat_result | None:
    """The metadata of what `relative` leads to, symlinks inside `root` followed."""
    with _rooted_open(root, relative, os.O_PATH, "inspecting") as fd:
        return None if fd is None else os.fstat(fd)


def read_capped(root: str, relative: str, cap: int) -> bytes | None:
    """A file's bytes, refusing more than `cap` of them."""
    with _rooted_open(root, relative, os.O_RDONLY, "reading") as fd:
        if fd is None:
            return None
        with open(fd, "rb", closefd=False) as source:
            data = source.read(cap + 1)
    if len(data) > cap:
        raise ThemeError(f"{shown(root, relative)} is larger than {cap} bytes")
    return data
