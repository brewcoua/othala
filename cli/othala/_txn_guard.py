"""`guard_files`: keep installers out of shell rc files (Rust `src/txn/ops/guard.rs`).

`begin` records ~/.zshrc and friends, and every file under ~/.config/fish/,
following links to the real file (usually in the config checkout). `end` puts
back what an installer changed and warns about each line it added. Reverting
`begin` does the same without the warnings.
"""

import json
import logging
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ._txn_fs import Loc, TxnFs
from ._txn_op import (
    Action,
    TxnError,
    artifact,
    capture,
    previous,
    restore,
)

_LOG = logging.getLogger(__name__)
FILES = (".zshrc", ".zshenv", ".bashrc", ".profile", ".bash_profile")
DIRS = (".config/fish",)
MAX_HOPS = 8
SLOT_BASE = 1_000_000


@dataclass
class _Drift:
    loc: Loc
    prev: dict[str, Any]
    added: list[str]


def _manifest_loc(txn_id: str) -> Loc:
    return Loc("state", f"txn/{txn_id}/guard/manifest.json")


def _load(fs: TxnFs, loc: Loc) -> dict[str, Any]:
    try:
        data = fs.read_file(loc)
    except FileNotFoundError:
        raise TxnError(f"the guard record {fs.show(loc)} is gone") from None
    try:
        manifest = json.loads(data)
        return {
            "records": [
                {"loc": Loc.parse(r["loc"]), "prev": r["prev"]}
                for r in manifest["records"]
            ],
            "dirs": [Loc.parse(d) for d in manifest["dirs"]],
        }
    except (ValueError, KeyError, TypeError) as error:
        raise TxnError(f"reading {fs.show(loc)}: {error}") from error


def _hop(fs: TxnFs, link: Loc, target: str) -> Loc | None:
    """Where the link at `link` points, as a location, or None outside every root."""
    parts: list[str] = []
    if not target.startswith("/"):
        parent = link.parent() or Loc(link.root, "")
        parts = [p for p in fs.abs(parent).split("/") if p]
    for part in target.split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return fs.locate("/" + "/".join(parts))


def _chain(fs: TxnFs, loc: Loc) -> list[Loc]:
    """`loc` and every link target after it, ending at a file, a missing path or a directory."""
    out = [loc]
    for _ in range(MAX_HOPS):
        cur = out[-1]
        target = fs.readlink(cur)
        if target is None:
            return out
        nxt = _hop(fs, cur, target)
        if nxt is None:
            _LOG.warning(
                "%s points outside what othala manages; its target is not guarded",
                fs.show(cur),
            )
            return out
        out.append(nxt)
    _LOG.warning("%s: too many links; the last is not guarded", fs.show(loc))
    return out


def _snapshot(fs: TxnFs, txn_id: str, index: int) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    dirs: list[Loc] = []
    paths = [Loc("home", rel) for rel in FILES]
    for rel in DIRS:
        links = _chain(fs, Loc("home", rel))
        meta = fs.lstat(links[-1])
        if meta is None or not stat.S_ISDIR(meta.st_mode):
            continue
        for child, child_meta in fs.walk(links[-1]):
            if stat.S_ISREG(child_meta.st_mode) or stat.S_ISLNK(child_meta.st_mode):
                paths.append(child)
        dirs.append(links[-1])
    seen: set[Loc] = set()
    for loc in (hop for path in paths for hop in _chain(fs, path)):
        if loc in seen:
            continue
        seen.add(loc)
        meta = fs.lstat(loc)
        if meta is not None and stat.S_ISDIR(meta.st_mode):
            continue
        slot = artifact(txn_id, SLOT_BASE + index * 1000 + len(records), "stash")
        records.append({"loc": loc, "prev": capture(fs, loc, slot)})
    return {"records": records, "dirs": dirs}


def _added(before: str, after: str) -> list[str]:
    had = set(before.splitlines())
    return [line for line in after.splitlines() if line.strip() and line not in had]


def _text(fs: TxnFs, loc: Loc) -> str:
    meta = fs.lstat(loc)
    if meta is not None and stat.S_ISREG(meta.st_mode):
        return fs.read_file(loc).decode(errors="replace")
    return ""


def _drift(fs: TxnFs, manifest: dict[str, Any]) -> list[_Drift]:
    out: list[_Drift] = []
    for record in manifest["records"]:
        loc, prev = record["loc"], record["prev"]
        now = fs.lstat(loc)
        before = ""
        match prev:
            case {"was": "file", "stash": raw, "mode": int(mode)}:
                try:
                    saved = fs.read_file(Loc.parse(raw))
                except FileNotFoundError:
                    raise TxnError(
                        f"the saved copy of {fs.show(loc)} is gone"
                    ) from None
                same = (
                    now is not None
                    and stat.S_ISREG(now.st_mode)
                    and stat.S_IMODE(now.st_mode) == mode
                    and fs.read_file(loc) == saved
                )
                changed, before = not same, saved.decode(errors="replace")
            case {"was": "link", "target": str(target)}:
                changed = fs.readlink(loc) != target
            case {"was": "absent"}:
                changed = now is not None
            case _:
                changed = False
        if changed:
            out.append(_Drift(loc, prev, _added(before, _text(fs, loc))))
    known = {record["loc"] for record in manifest["records"]}
    for directory in manifest["dirs"]:
        for child, meta in fs.walk(directory):
            if (
                stat.S_ISREG(meta.st_mode) or stat.S_ISLNK(meta.st_mode)
            ) and child not in known:
                out.append(
                    _Drift(child, {"was": "absent"}, _added("", _text(fs, child)))
                )
    return out


def _put_back(fs: TxnFs, manifest: dict[str, Any], *, log: bool) -> int:
    drifted = _drift(fs, manifest)
    for drift in drifted:
        if log:
            for line in drift.added:
                _LOG.warning("an installer added to %s: %s", fs.show(drift.loc), line)
        restore(fs, drift.loc, previous(drift.prev))
    return len(drifted)


def guard_files_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    phase = spec["phase"]
    if phase not in ("begin", "end"):
        raise ValueError("unknown guard phase")

    def prepare(txn_id: str, index: int) -> dict[str, Any]:
        loc = _manifest_loc(txn_id)
        if phase == "begin":
            manifest = _snapshot(fs, txn_id, index)
            body = {
                "records": [
                    {"loc": r["loc"].wire(), "prev": r["prev"]}
                    for r in manifest["records"]
                ],
                "dirs": [d.wire() for d in manifest["dirs"]],
            }
            # Written last: a manifest implies every copy it names exists.
            fs.write_file(
                loc,
                json.dumps(body, separators=(",", ":")).encode(),
                0o600,
                parents_mode=0o700,
            )
        elif fs.lstat(loc) is None:
            raise TxnError("no GuardFiles::begin earlier in this transaction")
        return {"undo": "guard", "manifest": loc.wire()}

    def apply(undo: dict[str, Any]) -> str | None:
        if phase == "begin":
            return None
        count = _put_back(fs, _load(fs, Loc.parse(undo["manifest"])), log=True)
        return f"{count} restored" if count else None

    return Action(
        {"op": "guard_files", "phase": phase},
        lambda: (
            "guard the shell rc files"
            if phase == "begin"
            else "put the shell rc files back"
        ),
        lambda: False,
        prepare,
        apply,
        lambda: None,
    )


def revert_guard_files(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    if undo.get("undo") != "guard":
        raise ValueError("guard: unexpected undo record")
    manifest = Loc.parse(undo["manifest"])

    def revert() -> None:
        if op["phase"] == "begin":
            _put_back(fs, _load(fs, manifest), log=False)

    return revert


BUILDERS = {"guard_files": guard_files_action}
REVERTERS = {"guard_files": revert_guard_files}
