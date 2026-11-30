"""Report pending link, merge and theme changes without applying them."""

import json
import os
import stat
import subprocess
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import PurePath
from typing import Any

from . import (
    _fsread,
    catalogue,
    cmd_module,
    kconfig,
    link,
    modules,
    render,
    resolve,
    snapshot,
    theme,
)
from . import _theme_files as files
from ._txn_fs import Loc, TxnFs
from .paths import PathError, Paths, display_path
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


def _compact(value: Any, *, sort_keys: bool = False) -> str:
    # These strings are also compared to the values already in Rust's merge record.
    if isinstance(value, dict):
        keys = sorted(value) if sort_keys else value
        entries = (
            f"{_compact(key)}:{_compact(value[key], sort_keys=sort_keys)}"
            for key in keys
        )
        return "{" + ",".join(entries) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_compact(v, sort_keys=sort_keys) for v in value) + "]"
    if isinstance(value, float):
        text = repr(value)
        mantissa, sep, exponent = text.partition("e")
        if sep:
            power = int(exponent)
            return (
                format(Decimal(text), "f") if power == -5 else f"{mantissa}e{power:+d}"
            )
        return text
    return json.dumps(value, ensure_ascii=False)


def _merge_object(shown: str, text: str) -> dict:
    value = theme._parse_json(text, f"{shown} is not JSON")
    if not isinstance(value, dict):
        raise PathError(
            f"{shown} is not a JSON object",
            "othala merges top-level keys only; fix or remove the file",
        )
    return value


def _merge_target(fs: TxnFs, loc: Loc, is_json: bool) -> str | dict:
    meta = fs.lstat(loc)
    if meta is None:
        return {} if is_json else ""
    shown = fs.show(loc)
    if stat.S_ISLNK(meta.st_mode):
        raise PathError(
            f"{shown} is a link, and the program that owns it would write through it into the checkout",
            "move the link aside (rm it, or copy its content over it) and run othala link again",
        )
    if not stat.S_ISREG(meta.st_mode):
        raise PathError(f"{shown} is not a file")
    try:
        text = fs.read_file(loc).decode()
    except UnicodeDecodeError as error:
        raise PathError(
            f"reading {shown}: stream did not contain valid UTF-8"
        ) from error
    return _merge_object(shown, text) if is_json else text


def _current_kconfig(lines: list[str], entry: kconfig.Entry) -> str | None:
    try:
        key, _ = kconfig._locate("", lines, entry)
    except kconfig.KconfigError:
        return None
    if key is not None and (parsed := kconfig._key_line(lines[key])) is not None:
        return lines[key][parsed.eq + 1 :].lstrip()
    return None


@dataclass
class _MergeTarget:
    now: str | dict
    merged: str | dict

    def changed(self) -> bool:
        return _compact(self.now, sort_keys=True) != _compact(
            self.merged, sort_keys=True
        )


def _merge_rows(fs: TxnFs, selected: Sequence[modules.Module]) -> Iterator[_Row]:
    paths = fs.paths
    text = files.read(paths.state, "merged.json")
    record = (
        {}
        if text is None
        else theme._parse_json(
            text, f"{files.shown(paths.state, 'merged.json')} is not valid JSON"
        )
    )
    if not isinstance(record, dict) or any(
        not isinstance(keys, dict) or any(not isinstance(v, str) for v in keys.values())
        for keys in record.values()
    ):
        raise PathError("merged.json must map target paths to string-valued keys")

    targets: dict[str, _MergeTarget] = {}
    edits: list[_Row] = []
    for module in selected:
        top = os.path.join(module.dir, "merge")
        for rel, kind in _fsread.walk(top):
            if kind == "dir":
                continue
            fragment = os.path.join(top, rel)
            source = display_path(_fsread.show(fragment, paths.home))
            if kind != "file":
                raise PathError(f"{source} is not a file; merge/ holds files")
            content = (
                files.read(
                    paths.root, os.path.relpath(fragment, paths.root), required=True
                )
                or ""
            )
            loc = Loc("home", rel)
            shown = fs.show(loc)
            path = display_path(os.path.join(paths.home, rel))
            is_json = PurePath(rel).suffix == ".json"
            if rel not in targets:
                now = _merge_target(fs, loc, is_json)
                targets[rel] = _MergeTarget(
                    now, dict(now) if isinstance(now, dict) else now
                )
            target = targets[rel]
            kept = render._kept(paths, rel)
            written = record.setdefault(rel, {})

            def take(
                key: str,
                ours: str,
                yours: str | None,
                *,
                kept: set[str] = kept,
                written: dict[str, str] = written,
                path: str = path,
                shown: str = shown,
            ) -> bool:
                if key in kept:
                    return False
                if yours == ours or key not in written or yours == written[key]:
                    written[key] = ours
                    return True
                value = "(removed)" if yours is None else yours
                edits.append(
                    _Row(
                        "?",
                        f"merge {shown} {key} (changed by hand: yours {value}, ours {ours})",
                        {
                            "area": "merge",
                            "change": "edited",
                            "path": path,
                            "key": key,
                            "yours": yours,
                            "ours": ours,
                        },
                    )
                )
                return False

            if isinstance(target.now, dict) and isinstance(target.merged, dict):
                for key, value in _merge_object(source, content).items():
                    yours = _compact(target.now[key]) if key in target.now else None
                    if take(key, _compact(value), yours):
                        target.merged[key] = value
            elif isinstance(target.now, str) and isinstance(target.merged, str):
                lines = kconfig.rust_lines(target.now)
                picks = [
                    entry
                    for entry in kconfig.parse(source, content)
                    if take(entry.id, entry.value, _current_kconfig(lines, entry))
                ]
                target.merged = kconfig.merge(shown, target.merged, picks)

    for rel, target in targets.items():
        if target.changed():
            yield _Row(
                "~",
                f"merge {fs.show(Loc('home', rel))} (keys from a module)",
                {
                    "area": "merge",
                    "change": "update",
                    "path": display_path(os.path.join(paths.home, rel)),
                },
            )
    yield from edits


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
    rows.extend(_merge_rows(fs, [modules.find(all_modules, name) for name in selected]))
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
