"""Plan the writes and reloads of a look change without changing the machine.

The order is the bash's: local.toml (for `set` and `unset`), theme.json, every
emitter's files, the catalogue, and the reloads last. The reloads cannot be
undone, so nothing reversible may come after them; they run only for emitters
whose files changed, which keeps a reapply of the same theme quiet.
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

from . import _theme_files as files
from . import catalogue, cmd_module, modules, screens, theme_local
from ._theme_files import ThemeError
from ._txn_fs import Loc, TxnFs
from .paths import Paths
from .render import MODE, Hook, Write, emitters, render
from .resolve import (
    State,
    ambient_file,
    keep_stamp,
    local_overrides,
    read_local,
    read_state,
    resolve,
    state_bytes,
)
from .theme import (
    _check_name,
    _current_wallpaper,
    _local_preset,
    _object,
    _read_preset,
    _state_value,
)
from .txn import _write_action


@dataclass(frozen=True)
class Wallpaper:
    """Which wallpaper the preset gets.

    own: the preset's own (`preset use`, `theme wallpaper --own`).
    carry: the one set with `theme wallpaper`, when there is one (`reapply`,
      `set`, `unset`).
    force: this file (`theme wallpaper <path>`), on one monitor under split
      (`--screen`).
    preset: a user preset's: its wallpaper, or the base's own, and its picks
      under split.
    """

    kind: str
    path: str | None = None
    screen: str | None = None
    screens: Mapping[str, str] = field(default_factory=dict)


OWN = Wallpaper("own")
CARRY = Wallpaper("carry")


@dataclass
class Request:
    preset: str
    wallpaper: Wallpaper
    # The new `[overrides]`, for `set`, `unset` and `preset use`.
    overrides: dict[str, Any] | None = None
    # Whether local.toml's `preset` becomes `preset` (`preset use`).
    pin: bool = False


@dataclass
class PresetPlan:
    state: State
    # Each write, in transaction order, and whether it is already done.
    writes: list[tuple[Write, bool]]
    hooks: list[Hook]
    warnings: list[str]


def default_preset(paths: Paths) -> str:
    """The preset to act on when none is named: the active one, else the machine's default from local.toml."""
    active = _object(_state_value(paths)).get("preset")
    name = active if isinstance(active, str) else _local_preset(read_local(paths))
    if name is None:
        raise ThemeError(
            "no preset is active and local.toml names none",
            "run othala preset use <name>",
        )
    try:
        return _check_name(name, "preset")
    except ValueError as error:
        raise ThemeError(str(error)) from error


def current_path(paths: Paths, path: str) -> str:
    """A path from an older state file: one that has since moved into its package reads as the package's image."""
    if PurePath(path).is_relative_to(PurePath(paths.data, "wallpapers")):
        return _current_wallpaper(paths, path)
    return path


def wallpaper_override(paths: Paths) -> str | None:
    """A wallpaper set with `othala theme wallpaper` is not part of the preset, so a reapply carries it over, or it would snap back."""
    picture = _object(_object(_state_value(paths)).get("wallpaper"))
    path = picture.get("path")
    if picture.get("override") is not True or not isinstance(path, str) or not path:
        return None
    return current_path(paths, path)


def _canonical(path: str) -> str:
    found = ambient_file(path)
    if found is None:
        raise ThemeError(f"no such wallpaper: {path}")
    return found


def _picks(
    paths: Paths,
    wallpaper: Wallpaper,
    mode: str,
    primary: str | None,
    previous: State | None,
) -> tuple[dict[str, str], str | None]:
    """Under split, each monitor's pick, carried over from the last apply; and
    the wallpaper to resolve with, which is the primary's pick."""

    def carried() -> dict[str, str]:
        if previous is None or previous["wallpaper"]["mode"] != "split":
            return {}
        return {
            screen: current_path(paths, path)
            for screen, path in previous["wallpaper"]["screens"].items()
        }

    match wallpaper.kind:
        case "own":
            return {}, None
        case "carry":
            return carried(), wallpaper_override(paths)
        case "force" if wallpaper.screen is not None and mode == "split":
            canonical = _canonical(wallpaper.path or "")
            picks = carried()
            picks[wallpaper.screen] = canonical
            own = primary is None or primary == wallpaper.screen
            return picks, canonical if own else wallpaper_override(paths)
        case "force":
            return {}, wallpaper.path
        case _:
            return dict(wallpaper.screens), wallpaper.path


def _lay_out(
    state: State, monitors: list[screens.Monitor], picks: dict[str, str]
) -> None:
    """What each monitor shows, into the state."""
    picture = state["wallpaper"]
    if picture["mode"] == "split" and picture["path"] is not None:
        # Entering split, every monitor starts on the wallpaper. A monitor
        # unplugged keeps its pick for when it is back.
        for monitor in monitors:
            picks.setdefault(monitor.name, picture["path"])
        picture["screens"] = dict(sorted(picks.items()))


def plan_apply(paths: Paths, request: Request) -> PresetPlan:
    """Resolve the preset and render every emitter. Nothing is written.

    A caller that applies the plan must hold the mutation lock while planning
    and applying it.
    """
    document = read_local(paths)
    fs = TxnFs(paths)

    def already_done(write: Write) -> bool:
        return _write_action(fs, write.loc, write.content, write.mode).already_done()

    writes: list[tuple[Write, bool]] = []
    # local.toml first: the preset resolves against the overrides it will hold.
    if request.overrides is None:
        overrides, local_changed = local_overrides(document), False
    else:
        content = theme_local.render(
            files.read(paths.config, "local.toml"),
            request.overrides,
            request.preset if request.pin else None,
        )
        local = Write(
            Loc("config", "local.toml"), paths.local_toml, content.encode(), MODE
        )
        local_changed = not already_done(local)
        if local_changed:
            writes.append((local, False))
        # In file order, as the file will be read back.
        overrides = local_overrides(tomllib.loads(content.removeprefix("﻿")))

    previous = read_state(paths)
    # Resolving checks the value; a bad one fails there.
    mode = "split" if overrides.get("wallpaper_mode") == "split" else "duplicate"
    warnings: list[str] = []
    monitors: list[screens.Monitor] = []
    if mode == "split":
        try:
            found = screens.all_monitors()
            monitors = screens.enabled(found, screens.primary())
        except ThemeError as error:
            warnings.append(
                f"no monitors to lay the wallpaper out on ({error}); it shows on all of them"
            )
    primary = monitors[0].name if monitors else None
    picks, forced = _picks(paths, request.wallpaper, mode, primary, previous)
    resolved = resolve(paths, request.preset, forced, overrides)
    own = picks.get(primary) if primary is not None else None
    if mode == "split" and own and resolved.state["wallpaper"]["path"] != own:
        # The primary moved to a monitor showing another pick.
        resolved = resolve(paths, request.preset, own, overrides)
    resolved.warnings.extend(warnings)
    state = resolved.state
    _lay_out(state, monitors, picks)
    keep_stamp(state, previous)
    state_file = Write(
        Loc("state", "theme.json"),
        f"{paths.state}/theme.json",
        state_bytes(state),
        MODE,
    )
    writes.append((state_file, already_done(state_file)))

    enabled = cmd_module.enabled(paths, modules.load_all(paths), modules.distro())
    hooks: list[Hook] = []
    for emitter in emitters(paths, enabled):
        rendered = render(paths, emitter, state)
        checked = [(write, already_done(write)) for write in rendered.files]
        writes.extend(checked)
        if any(not done for _, done in checked):
            for hook in rendered.hooks:
                if hook not in hooks:
                    hooks.append(hook)

    # The catalogue follows an override or a new preset rather than waiting
    # to be rebuilt by hand.
    if local_changed or catalogue.stale(paths):
        try:
            index = catalogue.build(paths, overrides)
        except ThemeError as error:
            raise ThemeError(
                f"could not build the catalogue: {error}", error.hint
            ) from error
        writes.extend(
            (write, already_done(write)) for write in [*index.cache, index.file]
        )
    return PresetPlan(state, writes, hooks, resolved.warnings)


def plan_preset_use(paths: Paths, name: str) -> PresetPlan:
    """A shipped preset starts over from its own look: no overrides, its own
    wallpaper. One of the user's brings back what it saved."""
    try:
        _check_name(name, "preset")
    except ValueError as error:
        raise ThemeError(str(error)) from error
    if files.exists(paths.root, f"presets/{name}/preset.json", required=True):
        return plan_apply(paths, Request(name, OWN, {}, pin=True))
    preset = _read_preset(paths, name)
    forced, kept = catalogue._prune(preset.wallpaper, preset.screens)
    warnings = []
    if preset.wallpaper is not None and forced is None:
        warnings.append(
            f"the wallpaper {preset.wallpaper} is gone; using the base's own"
        )
    warnings.extend(
        f"the wallpaper {path} for {screen} is gone"
        for screen, path in preset.screens.items()
        if screen not in kept
    )
    request = Request(
        preset.base,
        Wallpaper("preset", forced, screens=kept),
        preset.overrides,
        pin=True,
    )
    plan = plan_apply(paths, request)
    plan.warnings[:0] = warnings
    return plan
