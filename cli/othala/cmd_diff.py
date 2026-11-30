"""Report pending link, merge and theme changes without applying them."""

import json
import os
import stat
import subprocess
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath

from . import (
    catalogue,
    cmd_module,
    link,
    merge,
    modules,
    render,
    resolve,
    snapshot,
    theme,
)
from ._txn_fs import Loc, TxnFs
from .paths import Paths, display_path
from .txn import _write_action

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


def _monitors() -> list[str]:
    """The enabled Plasma outputs, with the primary first."""
    executable = snapshot._which("kscreen-doctor")
    if executable is None:
        return []
    try:
        result = subprocess.run(
            [executable, "-j"],
            env={
                key: value
                for key, value in os.environ.items()
                if key in snapshot._ALLOWED_ENV
                or key.startswith(("LC_", "XDG_", "OTHALA_"))
            },
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=10,
        )
        connected = [o for o in json.loads(result.stdout)["outputs"] if o["connected"]]
        enabled = [o for o in connected if o["enabled"]]
        primary = next((o["name"] for o in connected if o.get("priority") == 1), None)
        names = [o["name"] for o in enabled]
        if primary not in names:
            primary = next(
                (o["name"] for o in enabled if o["pos"] == {"x": 0, "y": 0}), None
            )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return []
    if primary in names:
        names.remove(primary)
        names.insert(0, primary)
    return names


def _carry_path(paths: Paths, path: str) -> str:
    if PurePath(path).is_relative_to(PurePath(paths.data, "wallpapers")):
        return theme._current_wallpaper(paths, path)
    return path


def _theme_rows(
    fs: TxnFs, selected: Sequence[str], log: Callable[[str, str], None]
) -> Iterator[_Row]:
    paths = fs.paths
    raw = theme._object(theme._state_value(paths))
    active = raw.get("preset")
    if not isinstance(active, str):
        log("debug", "no preset is active, so there is no theme drift")
        return
    previous = resolve.read_state(paths)
    overrides = resolve.local_overrides(resolve.read_local(paths))
    picture = theme._object(raw.get("wallpaper"))
    forced = picture.get("path")
    forced = (
        _carry_path(paths, forced)
        if picture.get("override") is True and isinstance(forced, str) and forced
        else None
    )
    screens = {}
    if previous is not None and previous["wallpaper"]["mode"] == "split":
        screens = {
            name: _carry_path(paths, path)
            for name, path in previous["wallpaper"]["screens"].items()
        }
    mode = overrides.get("wallpaper_mode")
    monitors = _monitors() if mode in ("split", "span") else []
    state = resolve.resolve(paths, active, forced, overrides).state
    if mode == "split" and monitors:
        own = screens.get(monitors[0])
        if own is not None and own != state["wallpaper"]["path"]:
            state = resolve.resolve(paths, active, own, overrides).state
    wallpaper = state["wallpaper"]
    if wallpaper["mode"] == "split" and wallpaper["path"] is not None:
        screens = {**dict.fromkeys(monitors, wallpaper["path"]), **screens}
        wallpaper["screens"] = dict(sorted(screens.items()))
    resolve.keep_stamp(state, previous)

    state_loc = Loc("state", "theme.json")
    writes = [
        render.Write(
            state_loc,
            os.path.join(paths.state, state_loc.rel),
            resolve.state_bytes(state),
            render.MODE,
        )
    ]
    for emitter in render.emitters(paths, selected):
        writes.extend(render.render(paths, emitter, state).files)
    for write in writes:
        meta = fs.lstat(write.loc)
        is_directory = meta is not None and stat.S_ISDIR(meta.st_mode)
        # Rust reports a directory blocking a file write as pending, too.
        if (
            not is_directory
            and _write_action(fs, write.loc, write.content, write.mode).already_done()
        ):
            continue
        sign, change, what = (
            ("+", "create", "missing")
            if meta is None
            else ("~", "update", "out of date")
        )
        yield _Row(
            sign,
            f"theme {fs.show(write.loc)} ({what} for {active})",
            {"area": "theme", "change": change, "path": display_path(write.path)},
        )
    # A reapply checks the catalogue too, but the catalogue itself is not drift.
    if catalogue.stale(paths):
        catalogue.build(paths, overrides)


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
    rows.extend(_theme_rows(fs, selected, log))
    if as_json:
        return (
            json.dumps([row.data for row in rows], ensure_ascii=False, indent=2) + "\n"
        )
    if not rows:
        log("info", "no drift: every link is in place and the theme is current")
    lines = []
    for row in rows:
        sign = row.sign
        if color:
            sign = f"{_STYLES.get(sign, _WARN_STYLE)}{sign}\x1b[0m"
        lines.append(f"{sign} {row.text}\n")
    return "".join(lines)
