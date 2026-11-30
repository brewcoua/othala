"""`othala theme check`: the data the theme engine reads is consistent.

Every scheme resolves, every preset names a scheme, a wallpaper and fonts that
exist, and the wallpaper manifest and the presets agree about each other. The
scheme check calls the engine's own resolver, so it cannot drift from what
`othala preset use` accepts. Problems are collected, not raised one at a time:
CI wants the whole list.
"""

import re
import stat
from typing import Any

from . import _theme_files as files
from ._theme_files import ThemeError
from .paths import Paths, display_path
from .render import shipped_names
from .resolve import scheme_colors
from .theme import _MISSING, _merge, _named_files, _read_json, _scheme

_SHA = re.compile(r"[0-9a-f]{64}\Z")


def _get(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, dict) else None


def _has_all(value: Any, name: str, fields: tuple[str, ...]) -> bool:
    table = _get(value, name)
    return isinstance(table, dict) and all(field in table for field in fields)


def _well_formed(value: Any) -> bool:
    """The shape the config repo's SPECS.md §3.1 asks of a preset file."""
    return (
        isinstance(_get(value, "name"), str)
        and isinstance(_get(value, "scheme"), str)
        and _has_all(value, "shape", ("radius", "gap", "border", "blur", "opacity"))
        and _has_all(value, "fonts", ("ui", "mono", "size"))
    )


def _shipped(paths: Paths, name: str) -> Any:
    """A shipped preset file with `presets/defaults.json` under it; None when it cannot be read."""
    try:
        preset = _read_json(paths.root, f"presets/{name}/preset.json", required=True)
        if preset is _MISSING:
            return None
        defaults = _read_json(paths.root, "presets/defaults.json", required=True)
        if defaults is _MISSING:
            return preset
        if not isinstance(defaults, dict):
            return None
        return _merge(defaults, preset)
    except ThemeError:
        return None


def _exists(paths: Paths, relative: str) -> bool:
    try:
        return files.exists(paths.root, relative)
    except ThemeError:
        return False


def _is_dir(paths: Paths, relative: str) -> bool:
    try:
        meta = files.metadata(paths.root, relative)
    except ThemeError:
        return False
    return meta is not None and stat.S_ISDIR(meta.st_mode)


def _check_schemes(paths: Paths, out: list[str]) -> None:
    for name in _named_files(paths.root, "schemes", ".json", required=True):
        relative = f"schemes/{name}.json"
        try:
            raw = _read_json(paths.root, relative)
        except ThemeError:
            raw = None
        if _get(raw, "variant") not in ("dark", "light"):
            out.append(f'scheme {name}: variant must be "dark" or "light"')
        try:
            scheme_colors(_scheme(paths.root, relative, required=True))
        except ThemeError:
            out.append(f"scheme {name}: does not resolve")


def _check_presets(paths: Paths, manifest: Any, out: list[str]) -> None:
    for name in shipped_names(paths):
        preset = _shipped(paths, name)
        if not _well_formed(preset):
            out.append(
                f"preset {name}: missing or malformed name, scheme, shape or fonts (config repo SPECS.md §3.1)"
            )
            continue
        scheme = preset["scheme"]
        if not _exists(paths, f"schemes/{scheme}.json"):
            out.append(f"preset {name}: no scheme named {scheme}")
        wallpaper = preset.get("wallpaper")
        if isinstance(wallpaper, str) and wallpaper:
            entry = _get(manifest, wallpaper)
            if entry is None:
                out.append(
                    f"preset {name}: wallpaper {wallpaper} is not in assets/wallpapers.json"
                )
            else:
                themes = _get(entry, "themes")
                if not isinstance(themes, list) or name not in [
                    t for t in themes if isinstance(t, str)
                ]:
                    out.append(
                        f"wallpaper {wallpaper}: does not list {name} in its themes[]"
                    )


def _is_number(value: Any) -> bool:
    return type(value) in (int, float)


def _check_manifest(paths: Paths, manifest: Any, out: list[str]) -> None:
    if not isinstance(manifest, dict):
        out.append("assets/wallpapers.json: not a JSON object")
        return
    bad = [
        name
        for name, entry in manifest.items()
        if not (
            isinstance(_get(entry, "source_url"), str)
            and isinstance(_get(entry, "sha256"), str)
            and _SHA.match(entry["sha256"])
            and _is_number(_get(entry, "bytes"))
            and isinstance(_get(entry, "themes"), list)
            and isinstance(_get(entry, "attribution"), str)
        )
    ]
    if bad:
        out.append(f"assets/wallpapers.json: malformed entries: {' '.join(bad)}")
    for wallpaper, entry in manifest.items():
        themes = _get(entry, "themes")
        for preset in themes if isinstance(themes, list) else []:
            if not isinstance(preset, str) or not preset:
                continue
            if not _is_dir(paths, f"presets/{preset}"):
                out.append(
                    f"wallpaper {wallpaper}: lists preset {preset}, which does not exist"
                )


def _check_fonts(paths: Paths, out: list[str]) -> None:
    """A font a preset names but assets/fonts.json does not list is a preset that renders in a fallback face on a fresh machine, with nothing to say why."""
    known = _read_json(paths.root, "assets/fonts.json", required=True)
    if known is _MISSING:
        raise ThemeError(f"{display_path(paths.root)}/assets/fonts.json is missing")
    used: set[tuple[str, str]] = set()
    for name in shipped_names(paths):
        preset = _shipped(paths, name)
        if preset is None:
            continue
        for slot in ("ui", "mono"):
            font = _get(_get(preset, "fonts"), slot)
            if isinstance(font, str):
                used.add((font, slot))
    for font, slot in sorted(used):
        entry = _get(known, font)
        if entry is None:
            out.append(f"font {font}: not in assets/fonts.json")
            continue
        listed = _get(entry, "used_for")
        listed = listed if isinstance(listed, str) else "null"
        if listed != slot:
            out.append(f"font {font}: listed as {listed}, used as {slot}")


def check(paths: Paths) -> list[str]:
    """Every problem found, in the order the bash check reported them."""
    out: list[str] = []
    manifest = _read_json(paths.root, "assets/wallpapers.json", required=True)
    if manifest is _MISSING:
        raise ThemeError(
            f"{display_path(paths.root)}/assets/wallpapers.json is missing"
        )
    _check_schemes(paths, out)
    _check_presets(paths, manifest, out)
    _check_manifest(paths, manifest, out)
    _check_fonts(paths, out)
    return out
