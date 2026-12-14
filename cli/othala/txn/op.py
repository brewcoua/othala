"""What every transaction op shares: the error, the action contract and the undo records."""

import errno
import stat
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from .fs import Loc, TxnFs, same_target

# Rust's Reversibility: `full` ops are undone exactly, `snapshot` ops only by a
# snapper pre/post pair, `none` ops (reloads, exec) have nothing to undo.
Reversibility = Literal["full", "snapshot", "none"]
_NOT_FULL: dict[str, Reversibility] = {
    # Only older journals hold reloads; they stay listed so rollback can pass them.
    "reload": "none",
    "exec": "none",
    "pgp_key_import": "snapshot",
    "package_install": "snapshot",
    "system_upgrade": "snapshot",
    "npm_install": "snapshot",
    "npm_update": "snapshot",
    "uv_install": "snapshot",
    "uv_update": "snapshot",
    "flatpak_install": "snapshot",
    "flatpak_update": "snapshot",
    "pull_in": "snapshot",
    "clone": "snapshot",
}


def reversibility(kind: str) -> Reversibility:
    return _NOT_FULL.get(kind, "full")


class TxnError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


@dataclass(frozen=True)
class Action:
    """One op: Rust's `Action` trait. `already_done` raises `TxnError` for Blocked."""

    wire: dict[str, Any]
    describe: Callable[[], str]
    already_done: Callable[[], bool]
    prepare: Callable[[str, int], dict[str, Any]]
    apply: Callable[[dict[str, Any]], str | None]
    verify: Callable[[], None]


@dataclass(frozen=True)
class SavedFile:
    stash: Loc
    mode: int


@dataclass(frozen=True)
class OldLink:
    target: str


Previous = Literal["absent", "dir"] | SavedFile | OldLink


def previous(value: object, stash: Loc | None = None) -> Previous:
    """Read a `Prev` record; with `stash`, a saved file must sit exactly there."""
    match value:
        case {"was": "absent"}:
            return "absent"
        case {"was": "dir"}:
            return "dir"
        case {"was": "link", "target": str(target)} if target and "\0" not in target:
            return OldLink(target)
        case {"was": "file", "stash": raw, "mode": int(mode)} if (
            type(mode) is int and 0 <= mode <= 0o7777
        ):
            where = Loc.parse(raw)
            if stash is None or where == stash:
                return SavedFile(where, mode)
    raise ValueError("invalid previous path state or stash")


def artifact(txn_id: str, index: int, directory: str) -> Loc:
    return Loc("state", f"txn/{txn_id}/{directory}/{index}")


def link_target(value: object) -> str:
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError("invalid symlink target")
    value.encode("utf-8")
    return value


def missing_dirs(fs: TxnFs, loc: Loc) -> list[Loc]:
    missing = []
    parent = loc.parent()
    while parent is not None:
        meta = fs.lstat(parent)
        if meta is not None:
            if stat.S_ISDIR(meta.st_mode) or (
                stat.S_ISLNK(meta.st_mode) and fs.directory_target(parent)
            ):
                break
            raise TxnError(f"{fs.show(parent)} is in the way: it is not a directory")
        missing.append(parent)
        parent = parent.parent()
    missing.reverse()
    return missing


def path_undo(made: list[Loc], prev: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "undo": "path",
        "prev": {"was": "absent"} if prev is None else prev,
        "made": [loc.wire() for loc in made],
    }


def capture(fs: TxnFs, loc: Loc, stash: Loc) -> dict[str, Any]:
    meta = fs.lstat(loc)
    if meta is None:
        return {"was": "absent"}
    if stat.S_ISLNK(meta.st_mode):
        return {"was": "link", "target": link_target(fs.readlink(loc))}
    if stat.S_ISDIR(meta.st_mode):
        return {"was": "dir"}
    if not stat.S_ISREG(meta.st_mode):
        raise TxnError(f"{fs.show(loc)} is a special file")
    fs.write_file(stash, fs.read_file(loc), 0o600, parents_mode=0o700)
    return {"was": "file", "stash": stash.wire(), "mode": stat.S_IMODE(meta.st_mode)}


def restore(fs: TxnFs, loc: Loc, prev: Previous) -> None:
    """Put back what `capture` saw. Idempotent."""
    meta = fs.lstat(loc)
    match prev:
        case "absent":
            if meta is not None:
                if stat.S_ISDIR(meta.st_mode):
                    raise TxnError(f"{fs.show(loc)} is now a directory; leaving it")
                fs.unlink(loc)
        case "dir":
            if meta is None:
                fs.mkdir(loc)
        case OldLink(target):
            if not same_target(fs.readlink(loc), target):
                fs.symlink(loc, target, replace=True)
        case SavedFile(stash, mode):
            try:
                data = fs.read_file(stash)
            except OSError as error:
                if error.errno != errno.ENOENT:
                    raise
                raise TxnError(
                    f"the saved copy of {fs.show(loc)} is gone ({fs.show(stash)})"
                ) from None
            same = (
                meta is not None
                and stat.S_ISREG(meta.st_mode)
                and stat.S_IMODE(meta.st_mode) == mode
                and meta.st_size == len(data)
                and fs.read_file(loc, len(data) + 1) == data
            )
            if not same:
                fs.write_file(loc, data, mode)
