"""What `othala link` would change now: one row per pending link or merged file."""

import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ..paths import display_path
from ..txn.fs import Loc, TxnFs
from . import merge
from . import plan as link


@dataclass(frozen=True)
class Row:
    sign: str
    text: str
    data: dict[str, str | None]


def link_rows(fs: TxnFs, plan: link.Plan) -> Iterator[Row]:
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
        yield Row(sign, f"link {fs.show(loc)} {rest}", data)


def merge_rows(fs: TxnFs, selected: Sequence[str]) -> Iterator[Row]:
    paths = fs.paths
    plan = merge.plan(paths, selected, lambda _: "keep")
    for loc, _, _ in plan.files:
        yield Row(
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
        yield Row(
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
