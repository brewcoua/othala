"""Ops for root-owned files and systemd units: `install_system_file` and `enable_unit`.

Wire formats and semantics are Rust's (`src/txn/ops/system.rs`). `/etc` is read
directly where it can be, and through `sudo cmp` where a file is not readable by
the user. Every write goes through `sudo install`, `cp`, `rm` and `rmdir`, never
through our own file handles.
"""

import stat
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import Any

from . import _proc
from ._txn_fs import Loc, TxnFs
from ._txn_op import (
    Action,
    SavedFile,
    TxnError,
    missing_dirs,
    path_undo,
    previous,
)
from ._txn_pkg import _check, _flag, _run, _text

# `systemctl is-enabled` states that leave nothing to enable: a unit with no
# [Install] section reports `static`, and `enable` on it is an error.
_SATISFIED = frozenset(
    {"enabled", "enabled-runtime", "static", "indirect", "alias", "generated"}
)


def _sudo(argv: list[str]) -> None:
    _check(argv, privileged=True, stdin="inherit")


def _sudo_quiet(argv: list[str]) -> _proc.Out:
    return _run(argv, privileged=True, stdin="inherit")


def same_content(fs: TxnFs, a: Loc, b: Loc) -> bool:
    """Whether `a` (a file we can read) and `b` (in `/etc`) hold the same bytes."""
    try:
        want = fs.read_file(a)
    except FileNotFoundError:
        return False
    if fs.lstat(b) is None:
        return False
    try:
        return fs.read_file(b) == want
    except OSError:
        # Unreadable to us (0600 root): ask root to compare.
        return _sudo_quiet(["cmp", "-s", fs.abs(a), fs.abs(b)]).code == 0


def _install_locations(spec: Mapping[str, Any]) -> tuple[Loc, Loc, Loc]:
    src = Loc.parse(spec["src"])
    dest = Loc.parse(spec["dest"])
    backup = Loc.parse(spec["backup"])
    if dest.root != "etc" or backup.root != "state":
        raise ValueError("system files must install into etc and back up into state")
    return src, dest, backup


def _regular_or_absent(fs: TxnFs, loc: Loc) -> None:
    meta = fs.lstat(loc)
    if meta is not None and not stat.S_ISREG(meta.st_mode):
        raise TxnError(f"{fs.abs(loc)} is in the way: it is not a regular file")


def install_system_file_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    src, dest, backup = _install_locations(spec)
    shown = fs.abs(dest)

    def already_done() -> bool:
        meta = fs.lstat(src)
        if meta is None or not stat.S_ISREG(meta.st_mode):
            raise TxnError(f"{fs.show(src)} is not a regular file")
        _regular_or_absent(fs, dest)
        missing_dirs(fs, dest)
        return same_content(fs, src, dest)

    def prepare(_txn_id: str, _index: int) -> dict[str, Any]:
        made = missing_dirs(fs, dest)
        meta = fs.lstat(dest)
        if meta is None:
            return path_undo(made)
        parent = backup.parent()
        if parent is not None:
            fs.mkdir(parent, 0o700)
        _regular_or_absent(fs, backup)
        _sudo(["cp", "-p", shown, fs.abs(backup)])
        return path_undo(
            made,
            {"was": "file", "stash": backup.wire(), "mode": stat.S_IMODE(meta.st_mode)},
        )

    def apply(_: dict[str, Any]) -> str | None:
        _sudo(
            ["install", "-D", "-m", "0644", "-o", "root", "-g", "root"]
            + [fs.abs(src), shown]
        )
        return None

    def verify() -> None:
        if not same_content(fs, src, dest):
            raise TxnError(f"{shown} does not match the repository after installing it")
        meta = fs.lstat(dest)
        if meta is None or stat.S_IMODE(meta.st_mode) != 0o644 or meta.st_uid != 0:
            raise TxnError(f"{shown} is not a root-owned 0644 file")

    return Action(
        {
            "op": "install_system_file",
            "src": src.wire(),
            "dest": dest.wire(),
            "backup": backup.wire(),
        },
        lambda: f"install {shown}",
        already_done,
        prepare,
        apply,
        verify,
    )


def revert_install_system_file(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    _, dest, backup = _install_locations(op)
    if undo.get("undo") != "path":
        return lambda: None
    prev = previous(undo["prev"], backup)
    made = [Loc.parse(loc) for loc in undo["made"]]
    if any(loc.root != "etc" or not dest.rel.startswith(loc.rel + "/") for loc in made):
        raise ValueError("system file undo has a directory outside its parents")

    def revert() -> None:
        if isinstance(prev, SavedFile):
            _regular_or_absent(fs, prev.stash)
            _regular_or_absent(fs, dest)
            _sudo(["cp", "-p", fs.abs(prev.stash), fs.abs(dest)])
            return
        if fs.lstat(dest) is not None:
            _sudo(["rm", "-f", "--", fs.abs(dest)])
        for directory in reversed(made):
            # Only if empty; anything else is someone else's.
            with suppress(TxnError):
                _sudo_quiet(["rmdir", "--", fs.abs(directory)])

    return revert


def unit_state(unit: str, *, user: bool = False) -> str:
    """What `systemctl is-enabled` says: `enabled`, `disabled`, `static`…"""
    argv = ["systemctl", *(["--user"] if user else []), "is-enabled", unit]
    return _run(argv).stdout.decode(errors="replace").strip()


def _unit(spec: Mapping[str, Any]) -> tuple[str, bool]:
    unit = _text(spec, "unit")
    if not unit or unit.startswith("-") or "\0" in unit:
        raise ValueError("expected a unit name")
    return unit, _flag(spec, "user")


def _change_unit(verb: str, unit: str, user: bool) -> None:
    if user:
        _check(["systemctl", "--user", verb, unit])
    else:
        _sudo(["systemctl", verb, unit])


def enable_unit_action(_fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    unit, user = _unit(spec)

    def already_done() -> bool:
        state = unit_state(unit, user=user)
        if state in _SATISFIED:
            return True
        if state == "masked":
            raise TxnError(f"{unit} is masked; unmask it first")
        return False

    def prepare(_txn_id: str, _index: int) -> dict[str, Any]:
        return {"undo": "value", "prev": unit_state(unit, user=user)}

    def apply(_: dict[str, Any]) -> str | None:
        _change_unit("enable", unit, user)
        return None

    def verify() -> None:
        state = unit_state(unit, user=user)
        if state not in _SATISFIED:
            raise TxnError(f"{unit} is {state} after enabling it")

    return Action(
        {"op": "enable_unit", "unit": unit, "user": user},
        lambda: f"enable the user unit {unit}" if user else f"enable {unit}",
        already_done,
        prepare,
        apply,
        verify,
    )


def revert_enable_unit(
    _fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    unit, user = _unit(op)
    prev = undo.get("prev") if undo.get("undo") == "value" else None
    if prev is not None and not isinstance(prev, str):
        raise ValueError("expected previous unit state")

    def revert() -> None:
        if prev not in _SATISFIED and unit_state(unit, user=user) == "enabled":
            _change_unit("disable", unit, user)

    return revert


BUILDERS = {
    "install_system_file": install_system_file_action,
    "enable_unit": enable_unit_action,
}
REVERTERS = {
    "install_system_file": revert_install_system_file,
    "enable_unit": revert_enable_unit,
}
