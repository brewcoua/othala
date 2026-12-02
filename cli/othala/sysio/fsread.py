"""Read-only filesystem helpers shared by the module loader and the link planner."""

import os
import stat
from pathlib import PurePosixPath
from typing import Literal

Kind = Literal["dir", "file", "symlink", "other"]


def show(path: str, home: str) -> str:
    """An absolute path for messages, with `~` for the home directory."""
    try:
        rest = PurePosixPath(path).relative_to(home)
    except ValueError:
        return path
    return "~" if not rest.parts else f"~/{rest}"


def lstat(path: str) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None


def kind(meta: os.stat_result) -> Kind:
    mode = meta.st_mode
    if stat.S_ISDIR(mode):
        return "dir"
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISREG(mode):
        return "file"
    return "other"


def kind_of(path: str) -> Kind | None:
    meta = lstat(path)
    return None if meta is None else kind(meta)


def listdir(path: str) -> list[str]:
    """The names in a directory, sorted; empty when it does not exist."""
    try:
        names = os.listdir(path)
    except (FileNotFoundError, NotADirectoryError):
        return []
    for name in names:
        try:
            os.fsencode(name).decode("utf-8")
        except UnicodeDecodeError:
            raise OSError(f"{path}: file name is not UTF-8: {name!r}") from None
    return sorted(names)


def walk(top: str) -> list[tuple[str, Kind]]:
    """Every path below `top` relative to it, without following symlinks.

    Sorted as strings, like the Rust walk, not in tree order.
    """
    out: list[tuple[str, Kind]] = []
    stack = [""]
    while stack:
        rel = stack.pop()
        directory = os.path.join(top, rel) if rel else top
        for name in listdir(directory):
            child = f"{rel}/{name}" if rel else name
            k = kind_of(os.path.join(top, child))
            if k is None:
                continue
            if k == "dir":
                stack.append(child)
            out.append((child, k))
    out.sort(key=lambda item: item[0])
    return out
