"""Resolve a preset, its scheme, wallpaper and overrides into the theme state.

Resolution order (config repo SPECS.md §3.4):

    presets/defaults.json, under presets/<name>/preset.json
      -> schemes/<scheme>.json (~/.config/othala/schemes/ first)
        -> [overrides] in ~/.config/othala/local.toml
          -> ~/.local/state/othala/theme.json

The state is a plain dict whose key order is the Rust struct's, so its bytes
match what the Rust binary writes.
"""

import json
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from os.path import join
from typing import Any

from . import _theme_files as files
from ._fsread import show
from ._theme_files import ThemeError
from .paths import Paths
from .theme import (
    _MISSING,
    _check_fields,
    _check_name,
    _check_string,
    _invalid_type,
    _number,
    _overrides,
    _parse_json,
    _read_json,
    _required,
    _scheme,
    _state,
    _u32,
)

SCHEMA = 2
# The role vocabulary (config repo SPECS.md §3.2): every scheme defines all of it.
ROLES = (
    "base",
    "surface",
    "surface_alt",
    "overlay",
    "on_surface",
    "on_surface_dim",
    "primary",
    "on_primary",
    "secondary",
    "on_secondary",
    "tertiary",
    "accent",
    "success",
    "warning",
    "error",
    "on_error",
    "border",
    "border_active",
    *(f"ansi{i}" for i in range(16)),
)
_SPEC_FIELDS = ("name", "scheme", "wallpaper", "wallpaper_mode", "shape", "fonts")
_META_FIELDS = (
    "source_url",
    "sha256",
    "bytes",
    "themes",
    "attribution",
    "tags",
    "name",
)
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")

State = dict[str, Any]


class ResolveError(ThemeError):
    """A preset that does not resolve.

    `str(error)` is the whole chain, outermost context first, as `{:#}` prints
    it; `outer` is the outermost message alone, which the catalogue keeps for a
    shipped preset that is broken.
    """

    def __init__(self, message: str, hint: str | None = None, outer: str | None = None):
        super().__init__(message, hint)
        self.outer = message if outer is None else outer


def _context(outer: str, error: Exception) -> ResolveError:
    return ResolveError(f"{outer}: {error}", getattr(error, "hint", None), outer=outer)


@dataclass
class Resolved:
    """A resolved preset and what it had to say along the way."""

    state: State
    warnings: list[str] = field(default_factory=list)


def is_hex(value: str) -> bool:
    """`#rrggbb`, either case."""
    return (
        len(value) == 7 and value[0] == "#" and all(c in _HEX_DIGITS for c in value[1:])
    )


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_light(state: Mapping[str, Any]) -> bool:
    return state["variant"] == "light"


def alpha_hex(state: Mapping[str, Any]) -> str:
    """The opacity as two hex digits, for the formats that take a colour and its alpha as one word."""
    opacity = state["shape"]["opacity"]
    alpha = int(min(max(opacity * 255.0 + 0.5, 0.0), 255.0))
    return f"{alpha:02x}"


def state_bytes(state: State) -> bytes:
    """The file's bytes: pretty JSON and a newline, as serde writes them."""
    return (json.dumps(state, indent=2, ensure_ascii=False) + "\n").encode()


def keep_stamp(state: State, previous: Mapping[str, Any] | None) -> None:
    """Keep the previous timestamp when nothing else changed.

    Applying the same preset twice then leaves theme.json as it was.
    """
    if previous is None:
        return
    same = {**previous, "applied_at": state["applied_at"]}
    # Compared as JSON: 1 and 1.0 are different numbers to the Rust reader.
    if json.dumps(same, sort_keys=True) == json.dumps(state, sort_keys=True):
        state["applied_at"] = previous["applied_at"]


def deep_merge(base: Any, over: Any) -> Any:
    """jq's `*`: objects merge recursively, anything else is replaced.

    Keys new to `base` are appended. Returns the merged value; `base` is not
    modified.
    """
    if not isinstance(base, dict) or not isinstance(over, dict):
        return over
    merged = dict(base)
    for key, value in over.items():
        merged[key] = deep_merge(base[key], value) if key in base else value
    return merged


def tilde(paths: Paths, path: str) -> str:
    return show(path, paths.home)


def _shipped(paths: Paths, name: str) -> Any:
    """A shipped preset file with `presets/defaults.json` under it; `_MISSING` when absent."""
    relative = f"presets/{name}/preset.json"
    preset = _read_json(paths.root, relative, required=True)
    if preset is _MISSING:
        return _MISSING
    defaults = _read_json(paths.root, "presets/defaults.json", required=True)
    if defaults is _MISSING:
        return preset
    if not isinstance(defaults, dict):
        raise ThemeError(
            "presets/defaults.json is not a JSON object (config repo SPECS.md §3.1)"
        )
    return deep_merge(defaults, preset)


def _manifest(paths: Paths) -> dict[str, Any]:
    """`assets/wallpapers.json`, checked against the Rust manifest struct."""
    relative = "assets/wallpapers.json"
    shown = files.shown(paths.root, relative)
    value = _read_json(paths.root, relative, required=True)
    if value is _MISSING:
        raise ThemeError(f"{shown} is missing")
    try:
        if not isinstance(value, dict):
            raise _invalid_type(value, "a map")
        for meta in value.values():
            if not isinstance(meta, dict):
                raise _invalid_type(meta, "struct WallpaperMeta")
            _check_fields(meta, _META_FIELDS)
            _required(meta, "source_url", "sha256", "bytes")
            _check_string(meta["source_url"])
            _check_string(meta["sha256"])
            if type(meta["bytes"]) is not int or not 0 <= meta["bytes"] < 2**64:
                raise _invalid_type(meta["bytes"], "u64")
            for key in ("themes", "tags"):
                if not isinstance(meta.get(key, []), list):
                    raise _invalid_type(meta[key], "a sequence")
                for item in meta.get(key, []):
                    _check_string(item)
            for key in ("attribution", "name"):
                if meta.get(key) is not None:
                    _check_string(meta[key])
    except ValueError as error:
        raise _context(f"{shown} is not a wallpaper manifest", error) from error
    return value


def read_manifest(paths: Paths) -> dict[str, Any]:
    return _manifest(paths)


def wallpaper_package_image(paths: Paths, package: str) -> str | None:
    """The first file in a package's `contents/images/`, as an absolute path."""
    directory = f"{package}/contents/images"
    for name in files.names(paths.home, directory):
        if files.is_file(paths.home, f"{directory}/{name}"):
            return join(paths.home, directory, name)
    return None


def wallpaper_file(paths: Paths, wallpaper: str) -> str | None:
    """Where a wallpaper lives once assets have been fetched: the image in its package."""
    return wallpaper_package_image(paths, f".local/share/wallpapers/{wallpaper}")


def _spec(name: str, merged: Any) -> dict[str, Any]:
    """The preset after the overrides, checked against the Rust spec struct."""
    try:
        if not isinstance(merged, dict):
            raise _invalid_type(merged, "struct PresetSpec")
        _check_fields(merged, _SPEC_FIELDS)
        for key in ("name", "wallpaper"):
            if merged.get(key) is not None:
                _check_string(merged[key])
        if merged.get("scheme") is not None:
            _check_name(merged["scheme"], "scheme")
        mode = merged.get("wallpaper_mode")
        if mode is not None:
            _check_string(mode)
            if mode not in ("duplicate", "split"):
                raise ValueError(
                    f"unknown variant `{mode}`, expected `duplicate` or `split`"
                )
    except ValueError as error:
        raise _context(
            f"preset {name} does not follow config repo SPECS.md §3.1", error
        ) from error
    return merged


def ambient_file(path: str) -> str | None:
    """The canonical path of a regular file, or None when there is none."""
    try:
        canonical = os.path.realpath(path, strict=True)
        return canonical if os.path.isfile(canonical) else None
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise ThemeError(
            f"inspecting {path}: {error.strerror} (os error {error.errno})"
        ) from error


def scheme_colors(scheme: Mapping[str, Any]) -> dict[str, str]:
    """A scheme's role -> `#rrggbb` map, lowercased, in role order.

    A role names a palette key or carries a literal hex value.
    """
    palette = scheme.get("palette", {})
    roles = scheme.get("roles", {})
    bad = [k for k, v in palette.items() if not is_hex(v)]
    if bad:
        raise ThemeError(f"palette entries are not #rrggbb: {', '.join(bad)}")
    missing = [r for r in ROLES if r not in roles]
    if missing:
        raise ThemeError(f"missing role(s): {', '.join(missing)}")
    colors: dict[str, str] = {}
    for role in ROLES:
        value = roles[role]
        if is_hex(value):
            hex_value = value
        elif value in palette:
            hex_value = palette[value]
        else:
            raise ThemeError(f'role {role} references unknown palette key "{value}"')
        colors[role] = hex_value.lower()
    return colors


def scheme_location(paths: Paths, name: str) -> tuple[str, str]:
    """The root and relative path a scheme is read from: the user's own, else the checkout's."""
    relative = f"schemes/{name}.json"
    return (
        paths.config if files.exists(paths.config, relative) else paths.root
    ), relative


def _merge_colors(colors: dict[str, str], over: Mapping[str, Any]) -> None:
    bad: list[str] = []
    for key, value in over.items():
        if key not in ROLES:
            raise ThemeError(f"{key} is not a colour role (config repo SPECS.md §3.2)")
        if isinstance(value, str) and is_hex(value):
            colors[key] = value
        else:
            bad.append(key)
    if bad:
        raise ThemeError(f"resolved colours are not #rrggbb: {', '.join(bad)}")


def _struct(value: Any, struct: str, fields: tuple[str, ...]) -> None:
    if not isinstance(value, dict):
        raise _invalid_type(value, f"struct {struct}")
    _check_fields(value, fields)
    _required(value, *fields)


def _shape_and_fonts(name: str, spec: Mapping[str, Any]) -> tuple[dict, dict]:
    missing = (
        f"preset {name} is missing shape or fonts fields (config repo SPECS.md §3.1)"
    )
    shape, fonts = spec.get("shape"), spec.get("fonts")
    if shape is None or fonts is None:
        raise ResolveError(missing)
    try:
        _struct(shape, "Shape", ("radius", "gap", "border", "blur", "opacity"))
        for key in ("radius", "gap", "border"):
            _u32(shape[key])
        if type(shape["blur"]) is not bool:
            raise _invalid_type(shape["blur"], "a boolean")
        _number(shape["opacity"])
        _struct(fonts, "Fonts", ("ui", "mono", "size"))
        _check_string(fonts["ui"])
        _check_string(fonts["mono"])
        _number(fonts["size"])
    except ValueError as error:
        raise ResolveError(f"{error}: {missing}", outer=str(error)) from error
    return (
        {k: shape[k] for k in ("radius", "gap", "border", "blur", "opacity")},
        {k: fonts[k] for k in ("ui", "mono", "size")},
    )


def resolve(
    paths: Paths,
    name: str,
    forced: str | None = None,
    overrides: Mapping[str, Any] | None = None,
    *,
    applied_at: str | None = None,
) -> Resolved:
    """Resolve the shipped preset `name`.

    `forced` is a wallpaper file that replaces the preset's own (`othala theme
    wallpaper <file>`); `overrides` is local.toml's `[overrides]` as JSON.
    """
    try:
        _check_name(name, "preset")
    except ValueError as error:
        raise ThemeError(str(error)) from error
    overrides = {} if overrides is None else overrides
    warnings: list[str] = []

    merged = _shipped(paths, name)
    if merged is _MISSING:
        raise ThemeError(f"no preset named {name}", "try: othala preset list")
    if not isinstance(merged, dict):
        raise ThemeError(
            f"preset {name} is not a JSON object (config repo SPECS.md §3.1)"
        )
    over = {k: v for k, v in overrides.items() if k not in ("colors", "layout")}
    if "layout" in overrides:
        warnings.append(
            "[overrides.layout] is ignored: the layout moved to Plasma; "
            "run othala theme unset layout"
        )
    spec = _spec(name, deep_merge(merged, over))

    # The scheme.
    scheme_name = spec.get("scheme")
    if scheme_name is None:
        raise ThemeError(f"preset {name} names no scheme")
    root, relative = scheme_location(paths, scheme_name)
    if root == paths.root and not files.exists(root, relative, required=True):
        raise ThemeError(
            f"preset {name} names scheme {scheme_name}, which is not in {join(root, 'schemes')}"
        )
    invalid = (
        f"scheme {files.shown(root, relative)} is invalid (config repo SPECS.md §3.2)"
    )
    try:
        scheme = _scheme(root, relative, required=root == paths.root)
        colors = scheme_colors(scheme)
    except ThemeError as error:
        raise _context(invalid, error) from error
    variant = scheme.get("variant")
    variant = "dark" if variant is None else variant

    # The wallpaper.
    wallpaper_id = spec.get("wallpaper") or None
    wallpaper: dict[str, Any] = {
        "id": wallpaper_id,
        "path": None,
        "override": False,
        "mode": spec.get("wallpaper_mode") or "duplicate",
        "screens": {},
    }
    if forced is not None:
        canonical = ambient_file(forced)
        if canonical is None:
            raise ThemeError(f"no such wallpaper: {forced}")
        base = os.path.basename(canonical)
        dot = base.rfind(".")
        wallpaper["id"] = base[:dot] if dot >= 0 else base
        wallpaper["path"] = canonical
        wallpaper["override"] = True
    elif wallpaper_id is not None:
        if wallpaper_id not in _manifest(paths):
            raise ThemeError(
                f"preset {name} references wallpaper {wallpaper_id}, "
                "which is not in assets/wallpapers.json"
            )
        image = wallpaper_file(paths, wallpaper_id)
        if image is None:
            shown = tilde(paths, join(paths.home, ".local/share/wallpapers"))
            warnings.append(
                f"wallpaper {wallpaper_id} is not installed under {shown}; colours still apply"
            )
        else:
            wallpaper["path"] = image

    # Colour overrides come last.
    if isinstance(overrides.get("colors"), dict):
        try:
            _merge_colors(colors, overrides["colors"])
        except ThemeError as error:
            raise _context(
                f"preset {name} resolved to invalid colours", error
            ) from error

    shape, fonts = _shape_and_fonts(name, spec)
    state: State = {
        "schema": SCHEMA,
        "preset": name,
        "name": spec["name"] if spec.get("name") is not None else name,
        "scheme": scheme_name,
        "variant": variant,
        "wallpaper": wallpaper,
        "colors": colors,
        "shape": shape,
        "fonts": fonts,
        "applied_at": applied_at if applied_at is not None else now_utc(),
    }
    return Resolved(state, warnings)


def read_local(paths: Paths) -> dict[str, Any]:
    """local.toml as a document; an absent file is an empty one."""
    text = files.read(paths.config, "local.toml")
    if text is None:
        return {}
    try:
        return tomllib.loads(text.removeprefix("﻿"))
    except (ValueError, RecursionError) as error:
        raise ThemeError(
            f"could not read {files.shown(paths.config, 'local.toml')}; "
            f"see config repo SPECS.md §9 for the supported syntax: {error}"
        ) from error


def local_overrides(document: Mapping[str, Any]) -> dict[str, Any]:
    """`[overrides]` and `[overrides.*]` as JSON, without the retired `match_wallpaper`."""
    return _overrides(dict(document))


def read_state(paths: Paths, *, strict: bool = False) -> State | None:
    """Read theme.json; report malformed state when it is required for rendering."""
    context = f"{files.shown(paths.state, 'theme.json')} is not a theme state"
    try:
        text = files.read(paths.state, "theme.json")
        value = None if text is None else _state(_parse_json(text, context))
    except (ThemeError, ValueError) as error:
        if strict:
            if isinstance(error, ThemeError):
                raise
            raise ThemeError(f"{context}: {error}") from error
        return None
    if value is None:
        return None
    wallpaper = value["wallpaper"]
    return {
        "schema": value.get("schema", 0),
        "preset": value["preset"],
        "name": value["name"],
        "scheme": value["scheme"],
        "variant": value["variant"],
        "wallpaper": {
            "id": wallpaper.get("id"),
            "path": wallpaper.get("path"),
            "override": wallpaper["override"],
            "mode": wallpaper.get("mode", "duplicate"),
            "screens": dict(sorted(wallpaper.get("screens", {}).items())),
        },
        "colors": value["colors"],
        "shape": {
            k: value["shape"][k] for k in ("radius", "gap", "border", "blur", "opacity")
        },
        "fonts": {k: value["fonts"][k] for k in ("ui", "mono", "size")},
        "applied_at": value.get("applied_at", ""),
    }
