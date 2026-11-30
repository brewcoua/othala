"""Read the current theme and list the on-disk presets and schemes."""

import json
import math
import re
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import PurePath

from . import _theme_files as files
from ._theme_files import ThemeError
from .paths import Paths

_STATE = "theme.json"
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_MISSING = object()
_SCHEME_META = ("name", "variant", "description")
_SCHEME_FIELDS = (*_SCHEME_META, "palette", "roles")


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _read_json(root: str, relative: str, *, required=False):
    text = files.read(root, relative, required=required)
    if text is None:
        return _MISSING
    return _parse_json(text, f"{files.shown(root, relative)} is not valid JSON")


def _parse_json(text: str, context: str):
    def invalid_number(token):
        raise ValueError(f"invalid JSON number: {token}")

    def finite(token):
        value = float(token)
        return value if math.isfinite(value) else invalid_number(token)

    try:
        value = json.loads(text, parse_constant=invalid_number, parse_float=finite)
        # Python accepts unpaired escaped surrogates that Rust rejects.
        if "\\u" in text:
            json.dumps(value, ensure_ascii=False).encode()
        return value
    except (ValueError, RecursionError) as error:
        raise ThemeError(f"{context}: {error}") from error


def _invalid_type(value, expected: str) -> ValueError:
    if value is None:
        actual = "null"
    elif isinstance(value, str):
        actual = f"string {json.dumps(value, ensure_ascii=False)}"
    elif isinstance(value, list):
        actual = "sequence"
    elif isinstance(value, dict):
        actual = "map"
    else:
        kind = {bool: "boolean", int: "integer", float: "floating point"}[type(value)]
        actual = f"{kind} `{json.dumps(value)}`"
    return ValueError(f"invalid type: {actual}, expected {expected}")


def _check_string(value) -> str:
    if not isinstance(value, str):
        raise _invalid_type(value, "a string")
    return value


def _check_name(value, kind: str) -> str:
    value = _check_string(value)
    if not _NAME.fullmatch(value):
        raise ValueError(
            f"invalid {kind} name {json.dumps(value, ensure_ascii=False)}: use lowercase "
            "letters, digits, '-' and '_', starting with a letter or digit"
        )
    return value


def _string_map(value) -> None:
    if not isinstance(value, dict):
        raise _invalid_type(value, "a map")
    for entry in value.values():
        _check_string(entry)


def _check_fields(document: dict, allowed: tuple[str, ...]) -> None:
    for key in document:
        if key not in allowed:
            fields = ", ".join(f"`{field}`" for field in allowed)
            raise ValueError(f"unknown field `{key}`, expected one of {fields}")


def _required(document: dict, *keys: str) -> None:
    for key in keys:
        if key not in document:
            raise ValueError(f"missing field `{key}`")


def _u32(value) -> None:
    if type(value) is not int or not 0 <= value < 2**32:
        raise _invalid_type(value, "u32")


def _number(value) -> None:
    if type(value) not in (int, float):
        raise _invalid_type(value, "a JSON number")


def _state(value) -> dict:
    if not isinstance(value, dict):
        raise _invalid_type(value, "struct State")
    _required(
        value,
        "preset",
        "name",
        "scheme",
        "variant",
        "wallpaper",
        "colors",
        "shape",
        "fonts",
    )
    _u32(value.get("schema", 0))
    _check_name(value["preset"], "preset")
    _check_name(value["scheme"], "scheme")
    for key in ("name", "variant"):
        _check_string(value[key])
    _check_string(value.get("applied_at", ""))
    _string_map(value["colors"])

    wallpaper = value["wallpaper"]
    if not isinstance(wallpaper, dict):
        raise _invalid_type(wallpaper, "struct Wallpaper")
    _required(wallpaper, "override")
    if type(wallpaper["override"]) is not bool:
        raise _invalid_type(wallpaper["override"], "a boolean")
    for key in ("id", "path"):
        if wallpaper.get(key) is not None:
            _check_string(wallpaper[key])
    mode = wallpaper.get("mode", "duplicate")
    _check_string(mode)
    if mode not in ("duplicate", "split"):
        raise ValueError(f"unknown variant `{mode}`, expected `duplicate` or `split`")
    _string_map(wallpaper.get("screens", {}))

    shape = value["shape"]
    if not isinstance(shape, dict):
        raise _invalid_type(shape, "struct Shape")
    fields = ("radius", "gap", "border", "blur", "opacity")
    _check_fields(shape, fields)
    _required(shape, *fields)
    for key in ("radius", "gap", "border"):
        _u32(shape[key])
    if type(shape["blur"]) is not bool:
        raise _invalid_type(shape["blur"], "a boolean")
    _number(shape["opacity"])

    fonts = value["fonts"]
    if not isinstance(fonts, dict):
        raise _invalid_type(fonts, "struct Fonts")
    fields = ("ui", "mono", "size")
    _check_fields(fonts, fields)
    _required(fonts, *fields)
    _check_string(fonts["ui"])
    _check_string(fonts["mono"])
    _number(fonts["size"])
    return value


def _state_if_valid(value) -> dict:
    try:
        return _state(value) if value is not _MISSING else {}
    except ValueError:
        return {}


def show(paths: Paths, *, as_json: bool) -> str:
    text = files.read(paths.state, _STATE)
    if text is None:
        raise ThemeError("no preset is active; run othala preset use <name>")
    if as_json:
        return text
    context = f"{files.shown(paths.state, _STATE)} is not a theme state"
    try:
        state = _state(_parse_json(text, context))
    except ValueError as error:
        raise ThemeError(f"{context}: {error}") from error
    picture = state["wallpaper"]
    wallpaper = next(
        (v for v in (picture.get("path"), picture.get("id")) if v is not None), "none"
    )
    shape = state["shape"]
    fonts = state["fonts"]
    colours = " ".join(
        f"{k}={v}" for k, v in state["colors"].items() if not k.startswith("ansi")
    )
    return (
        f"preset:    {state['name']} ({state['preset']})\n"
        f"scheme:    {state['scheme']} [{state['variant']}]\n"
        f"wallpaper: {wallpaper}\n"
        f"shape:     radius {shape['radius']} gap {shape['gap']} border {shape['border']}"
        f" blur {json.dumps(shape['blur'])} opacity {shape['opacity']}\n"
        f"fonts:     {fonts['ui']} / {fonts['mono']} {fonts['size']}\n"
        f"applied:   {state.get('applied_at', '')}\n"
        f"colours:   {colours}\n"
    )


def _state_value(paths: Paths):
    try:
        return _read_json(paths.state, _STATE)
    except ThemeError:
        return _MISSING


def _scheme(root: str, relative: str, *, required: bool) -> dict:
    value = _read_json(root, relative, required=required)
    path = files.shown(root, relative)
    if value is _MISSING:
        raise ThemeError(f"{path} is missing")
    try:
        # serde also reads a struct from a positional sequence of its fields.
        if isinstance(value, list):
            if len(value) > len(_SCHEME_FIELDS):
                raise ValueError(
                    f"invalid length {len(value)}, expected fewer elements in array"
                )
            value = dict(zip(_SCHEME_FIELDS, value))
        if not isinstance(value, dict):
            raise _invalid_type(value, "struct Scheme")
        _check_fields(value, _SCHEME_FIELDS)
        for key in _SCHEME_META:
            if value.get(key) is not None:
                _check_string(value[key])
        for key in ("palette", "roles"):
            _string_map(value.get(key, {}))
    except ValueError as error:
        raise ThemeError(f"{path} is not a scheme: {error}") from error
    return value


def _named_files(root: str, directory: str, suffix: str, *, required=False):
    for entry in files.names(root, directory, required=required):
        name = entry.removesuffix(suffix)
        if name != entry and _NAME.fullmatch(name):
            yield name


def _list_output(rows: list[dict], lines: list[str], as_json: bool) -> str:
    return (
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
        if as_json
        else "".join(lines)
    )


def list_schemes(paths: Paths, *, as_json: bool) -> str:
    active = _state_if_valid(_state_value(paths)).get("scheme")
    shipped = set(_named_files(paths.root, "schemes", ".json", required=True))
    user = set(_named_files(paths.config, "schemes", ".json"))
    rows, lines = [], []
    for name in sorted(shipped | user):
        relative = f"schemes/{name}.json"
        local = files.exists(paths.config, relative)
        scheme = _scheme(
            paths.config if local else paths.root, relative, required=not local
        )
        variant = scheme.get("variant")
        variant = "dark" if variant is None else variant
        rows.append(
            {
                "scheme": name,
                "name": scheme.get("name"),
                "variant": variant,
                "description": scheme.get("description"),
                "active": name == active,
                "user": name in user,
            }
        )
        marker = "* " if name == active else "  "
        source = "user" if name in user else "shipped"
        lines.append(f"{marker}{name} {source:<8} {variant}\n")
    return _list_output(rows, lines, as_json)


def _merge(base, override):
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    result = base.copy()
    for key, value in override.items():
        result[key] = _merge(base.get(key), value)
    return result


def _toml_to_json(value):
    if isinstance(value, dict):
        return {key: _toml_to_json(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_toml_to_json(child) for child in value]
    if isinstance(value, (date, datetime, time)):
        text = re.sub(r"(\.\d*?[1-9])0+(?=[+-]|$)", r"\1", value.isoformat())
        return text.removesuffix("+00:00") + "Z" if text.endswith("+00:00") else text
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _local_preset(document: dict) -> str | None:
    return next(
        (
            document[key]
            for key in ("preset", "theme")
            if isinstance(document.get(key), str)
        ),
        None,
    )


def _overrides(document: dict) -> dict:
    overrides = _toml_to_json(_object(document.get("overrides")))
    overrides.pop("match_wallpaper", None)
    return overrides


@dataclass
class _Preset:
    base: str
    wallpaper: str | None
    screens: dict
    overrides: dict

    def matches(self, other: "_Preset | None") -> bool:
        if other is None or self.base != other.base or self.screens != other.screens:
            return False
        if self.wallpaper != other.wallpaper and (
            self.wallpaper is None
            or other.wallpaper is None
            or self.wallpaper.startswith("./") != other.wallpaper.startswith("./")
            or PurePath(self.wallpaper) != PurePath(other.wallpaper)
        ):
            return False
        # JSON numbers and booleans are distinct in the Rust value model.
        return json.dumps(self.overrides, sort_keys=True) == json.dumps(
            other.overrides, sort_keys=True
        )


def _capture(paths: Paths, active, value) -> _Preset | None:
    try:
        text = files.read(paths.config, "local.toml")
        local = tomllib.loads((text or "").removeprefix("\ufeff"))
        base = active if isinstance(active, str) else _local_preset(local)
        base = _check_name(base, "preset")
    except (ValueError, ThemeError, RecursionError):
        return None
    picture = _object(_object(value).get("wallpaper"))
    wallpaper = picture.get("path")
    if (
        picture.get("override") is not True
        or not isinstance(wallpaper, str)
        or not wallpaper
    ):
        wallpaper = None
    elif PurePath(wallpaper).is_relative_to(PurePath(paths.data, "wallpapers")):
        wallpaper = _current_wallpaper(paths, wallpaper)
    valid_picture = _state_if_valid(value).get("wallpaper", {})
    screens = (
        valid_picture.get("screens", {}) if valid_picture.get("mode") == "split" else {}
    )
    return _Preset(base, wallpaper, screens, _overrides(local))


def _current_wallpaper(paths: Paths, wallpaper: str) -> str:
    legacy = PurePath(wallpaper).relative_to(PurePath(paths.data, "wallpapers"))
    if not legacy.name or ".." in legacy.parts or "\0" in str(legacy):
        return wallpaper
    try:
        if not files.exists(paths.data, f"wallpapers/{legacy}"):
            directory = f".local/share/wallpapers/{legacy.stem}/contents/images"
            for name in files.names(paths.home, directory, required=True):
                # Rust's stat follows confined symlinks, and accepts only files.
                if files.is_file(paths.home, f"{directory}/{name}"):
                    return files.shown(paths.home, f"{directory}/{name}")
    except ThemeError:
        pass
    return wallpaper


def _read_preset(paths: Paths, name: str) -> _Preset:
    relative = f"presets/{name}.toml"
    text = files.read(paths.config, relative)
    if text is None:
        raise ThemeError(f"no preset named {name}", "try: othala preset list")
    try:
        document = tomllib.loads(text.removeprefix("\ufeff"))
        base = _local_preset(document)
        if base is None:
            raise ValueError("it names no preset")
        base = _check_name(base, "preset")
    except (ValueError, RecursionError) as error:
        raise ThemeError(
            f"{files.shown(paths.config, relative)} is not a preset: {error}"
        ) from error
    wallpaper = document.get("wallpaper")
    screens = _object(document.get("screens"))
    return _Preset(
        base,
        wallpaper if isinstance(wallpaper, str) else None,
        {
            key: value
            for key, value in sorted(screens.items())
            if isinstance(value, str)
        },
        _overrides(document),
    )


def _preset_line(active: bool, name: str, source: str, base, wallpaper) -> str:
    marker = "* " if active else "  "
    base = base if isinstance(base, str) else "-"
    wallpaper = wallpaper if isinstance(wallpaper, str) else "-"
    return f"{marker}{name} {source:<8} {base:<16} {wallpaper}\n"


def list_presets(paths: Paths, *, as_json: bool) -> str:
    value = _state_value(paths)
    active = _object(value).get("preset")
    current = _capture(paths, active, value)
    rows, lines = [], []
    for name in files.names(paths.root, "presets", required=True):
        relative = f"presets/{name}/preset.json"
        if not _NAME.fullmatch(name) or not files.exists(
            paths.root, relative, required=True
        ):
            continue
        preset = _read_json(paths.root, relative, required=True)
        if preset is not _MISSING:
            defaults = _read_json(paths.root, "presets/defaults.json", required=True)
            if defaults is not _MISSING and not isinstance(defaults, dict):
                raise ThemeError(
                    "presets/defaults.json is not a JSON object (config repo SPECS.md §3.1)"
                )
            if defaults is not _MISSING:
                preset = _merge(defaults, preset)
        fields = _object(preset)
        rows.append(
            {
                "preset": name,
                "shipped": True,
                "active": name == active,
                "name": fields.get("name"),
                "scheme": fields.get("scheme"),
                "wallpaper": fields.get("wallpaper"),
            }
        )
        lines.append(
            _preset_line(
                name == active,
                name,
                "shipped",
                fields.get("scheme"),
                fields.get("wallpaper"),
            )
        )
    for name in _named_files(paths.config, "presets", ".toml"):
        preset = _read_preset(paths, name)
        selected = preset.matches(current)
        rows.append(
            {
                "preset": name,
                "shipped": False,
                "active": selected,
                "base": preset.base,
                "wallpaper": preset.wallpaper,
                "screens": preset.screens,
                "overrides": preset.overrides,
            }
        )
        wallpaper = (
            PurePath(preset.wallpaper).name if preset.wallpaper is not None else None
        )
        lines.append(
            _preset_line(selected, name, "user", f"on {preset.base}", wallpaper or None)
        )
    return _list_output(rows, lines, as_json)
