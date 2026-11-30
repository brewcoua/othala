"""Plan the writes and reloads of `preset use` without changing the machine."""

import json
from dataclasses import dataclass
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AoT, Table

from . import _theme_files as files
from . import catalogue, cmd_module, modules
from ._theme_files import ThemeError
from ._txn_fs import Loc, TxnFs
from .paths import Paths
from .render import MODE, Hook, Write, emitters, render
from .resolve import (
    State,
    keep_stamp,
    local_overrides,
    read_state,
    resolve,
    state_bytes,
)
from .theme import _check_name, _read_preset, _toml_to_json
from .txn import _write_action

_LOCAL_HEADER = (
    "# othala machine configuration (config repo SPECS.md §9).\n"
    '# The [overrides] sections below are written by "othala theme set".\n'
)


@dataclass
class PresetPlan:
    state: State
    # Each write, in transaction order, and whether it is already done.
    writes: list[tuple[Write, bool]]
    hooks: list[Hook]
    warnings: list[str]


def _sync_overrides(table: Table, overrides: dict[str, Any], *, top: bool) -> None:
    # Update in place so existing keys keep their comments and order.
    for key in list(table):
        if key not in overrides:
            del table[key]
    for key, value in overrides.items():
        current = table.get(key)
        if top and isinstance(value, dict):
            if not isinstance(current, Table):
                current = tomlkit.table()
                table[key] = current
            _sync_overrides(current, value, top=False)
        elif key not in table or json.dumps(_toml_to_json(current)) != json.dumps(
            value
        ):
            table[key] = value


def _insert_preset(doc: tomlkit.TOMLDocument, base: str) -> None:
    # Rust keeps the comments and blank lines in front of the first header with
    # that header, so the new key lands before them and no blank line is added.
    body = doc.body
    first = next(
        (i for i, (_, item) in enumerate(body) if isinstance(item, Table | AoT)),
        None,
    )
    if first is None:
        doc["preset"] = base
        return
    while first and body[first - 1][0] is None:
        first -= 1
    # tomlkit has no public insert at a position; uv.lock pins its version.
    doc._insert_at(first, "preset", base)


def _local_with_preset(
    paths: Paths, base: str, overrides: dict[str, Any]
) -> tuple[Write, dict[str, Any]]:
    text = files.read(paths.config, "local.toml")
    if text is None:
        text = _LOCAL_HEADER
    try:
        doc = tomlkit.parse(text.removeprefix("\ufeff"))
        legacy = doc.pop("theme", None)
        if "preset" not in doc and legacy is not None:
            doc["preset"] = legacy
        if "preset" in doc:
            doc["preset"] = base
        else:
            _insert_preset(doc, base)
        if not overrides:
            doc.pop("overrides", None)
        else:
            table = doc.get("overrides")
            if not isinstance(table, Table):
                table = tomlkit.table()
                doc["overrides"] = table
            _sync_overrides(table, overrides, top=True)
        content = (doc.as_string().rstrip() + "\n").encode()
    except (TOMLKitError, ValueError) as error:
        raise ThemeError(
            f"could not edit {paths.local_toml}; "
            f"see config repo SPECS.md §9 for the supported syntax: {error}"
        ) from error
    write = Write(Loc("config", "local.toml"), paths.local_toml, content, MODE)
    return write, doc.unwrap()


def plan_preset_use(paths: Paths, name: str, *, for_apply: bool = False) -> PresetPlan:
    """Resolve a shipped or saved preset and precheck its filesystem writes.

    A caller that applies the plan must hold the mutation lock while planning
    and applying it.
    """
    try:
        _check_name(name, "preset")
    except ValueError as error:
        raise ThemeError(str(error)) from error
    warnings: list[str] = []
    forced = None
    overrides: dict[str, Any] = {}
    if not files.exists(paths.root, f"presets/{name}/preset.json", required=True):
        preset = _read_preset(paths, name)
        name, overrides = preset.base, preset.overrides
        forced, screens = catalogue._prune(preset.wallpaper, preset.screens)
        if preset.wallpaper is not None and forced is None:
            warnings.append(
                f"the wallpaper {preset.wallpaper} is gone; using the base's own"
            )
        warnings.extend(
            f"the wallpaper {path} for {screen} is gone"
            for screen, path in preset.screens.items()
            if screen not in screens
        )
    local, document = _local_with_preset(paths, name, overrides)
    overrides = local_overrides(document)
    fs = TxnFs(paths)

    def already_done(write: Write) -> bool:
        return _write_action(fs, write.loc, write.content, write.mode).already_done()

    local_changed = not already_done(local)
    writes = [(local, False)] if local_changed else []
    resolved = resolve(paths, name, forced, overrides)
    state = resolved.state
    if (
        overrides.get("wallpaper_mode") == "split"
        or state["wallpaper"]["mode"] == "split"
    ):
        raise ThemeError(
            "applying split wallpapers is not yet ported",
            "use the Rust othala to apply this preset",
        )
    keep_stamp(state, read_state(paths))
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

    if local_changed or catalogue.stale(paths):
        index = catalogue.build(paths, overrides, require_complete=for_apply)
        writes.extend(
            (write, already_done(write)) for write in [*index.cache, index.file]
        )
    return PresetPlan(state, writes, hooks, warnings + resolved.warnings)
