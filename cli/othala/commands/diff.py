"""Report pending link and merge changes without applying them."""

import json
import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime

from ..link import merge
from ..link import plan as link
from ..modules import catalog as modules
from ..paths import Paths, display_path
from ..txn.fs import Loc, TxnFs
from . import module as cmd_module

_STYLES = {"+": "\x1b[32m", "!": "\x1b[1m\x1b[31m"}
_WARN_STYLE = "\x1b[1m\x1b[33m"


@dataclass(frozen=True)
class _Row:
    sign: str
    text: str
    data: dict[str, str | None]


def _link_rows(fs: TxnFs, plan: link.Plan) -> Iterator[_Row]:
    paths = fs.paths
    for change in plan.pending():
        loc = Loc("home", change.link)
        target, was = map(display_path, (change.target, change.was))
        data: dict[str, str | None] = {
            "area": "link",
            "change": change.kind,
            "path": display_path(os.path.join(paths.home, change.link)),
        }
        if change.kind in ("stale", "unlink"):
            data["was"] = was
            sign, rest = "-", f"(dangling link to {was})"
        else:
            data["target"] = target
            sign, rest = "+", f"→ {target}"
            if change.kind == "relink":
                data["was"] = was
                sign, rest = "~", f"{rest} (now → {was})"
            elif change.backup is not None and change.kind == "conflict":
                backup = Loc("state", change.backup)
                data["backup"] = display_path(os.path.join(paths.state, backup.rel))
                sign, rest = "!", f"{rest} (in the way; backed up to {fs.show(backup)})"
            elif change.kind == "replace":
                sign, rest = "~", f"{rest} (replaces a directory of dangling links)"
        yield _Row(sign, f"link {fs.show(loc)} {rest}", data)


def _merge_rows(fs: TxnFs, selected: Sequence[str]) -> Iterator[_Row]:
    paths = fs.paths
    plan = merge.plan(paths, selected, lambda _: "keep")
    for loc, _, _ in plan.files:
        yield _Row(
            "~",
            f"merge {fs.show(loc)} (keys from a module)",
            {
                "area": "merge",
                "change": "update",
                "path": display_path(os.path.join(paths.home, loc.rel)),
            },
        )
    for edit in plan.edits:
        value = "(removed)" if edit.yours is None else edit.yours
        yield _Row(
            "?",
            f"merge {fs.show(edit.target)} {edit.key} (changed by hand: yours {value}, ours {edit.ours})",
            {
                "area": "merge",
                "change": "edited",
                "path": display_path(os.path.join(paths.home, edit.target.rel)),
                "key": edit.key,
                "yours": edit.yours,
                "ours": edit.ours,
            },
        )


def run(
    paths: Paths, *, as_json: bool, color: bool, log: Callable[[str, str], None]
) -> str:
    fs = TxnFs(paths)
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    selected = cmd_module.enabled(paths, all_modules, machine)
    stow = link.StowDir.modules(paths, all_modules, selected, machine)
    plan = link.link(
        paths, stow, stow.packages(), datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    rows = list(_link_rows(fs, plan))
    rows.extend(_merge_rows(fs, selected))
    if as_json:
        return (
            json.dumps([row.data for row in rows], ensure_ascii=False, indent=2) + "\n"
        )
    if not rows:
        log("info", "no drift: every link and merged key is in place")
    lines = []
    for row in rows:
        sign = row.sign
        if color:
            sign = f"{_STYLES.get(sign, _WARN_STYLE)}{sign}\x1b[0m"
        lines.append(f"{sign} {row.text}\n")
    return "".join(lines)
