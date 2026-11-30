"""The catalogue, `~/.local/state/othala/themes.json` (docs/cli.md#the-catalogue).

Every shipped and user preset resolved as though it had been applied, every
scheme's colours, every wallpaper on this machine, and the overrides in force.

`othala wallpaper list` matches on the wallpapers' colours from it, which are
worked out from each installed image as the catalogue is built.
"""

import json
import logging
import os
from collections.abc import Mapping
from os.path import join
from pathlib import PurePath
from typing import Any

from . import _theme_files as files
from . import palette
from ._theme_files import ThemeError
from ._txn_fs import Loc
from .paths import Paths
from .render import MODE, Write, shipped_names
from .resolve import (
    SCHEMA,
    State,
    ambient_file,
    now_utc,
    read_manifest,
    resolve,
    scheme_colors,
    scheme_location,
    wallpaper_file,
)
from .theme import _named_files, _read_preset, _scheme

_LOG = logging.getLogger(__name__)
# The original wallpaper is the input; keep the existing encoded size limit.
_MAX_SOURCE = 256 << 20


def _entry(state: State) -> dict[str, Any]:
    """A resolved state as the catalogue lists it, without its stamp or schema."""
    return {k: v for k, v in state.items() if k not in ("applied_at", "schema")}


def _missing(path: str) -> bool:
    try:
        return ambient_file(path) is None
    except ThemeError:
        return True


def _prune(
    wallpaper: str | None, screens: Mapping[str, str]
) -> tuple[str | None, dict]:
    """A user preset without the pictures no longer on this machine, so the base's own stand in."""
    if wallpaper is not None and _missing(wallpaper):
        wallpaper = None
    return wallpaper, {k: v for k, v in screens.items() if not _missing(v)}


def _presets(paths: Paths, overrides: Mapping[str, Any]) -> tuple[list, list]:
    presets: list[dict[str, Any]] = []
    broken: list[dict[str, Any]] = []
    for name in shipped_names(paths):
        try:
            entry = _entry(resolve(paths, name, None, overrides).state)
        except ThemeError as error:
            # A shipped preset reports its outermost message only.
            message = getattr(error, "outer", str(error))
            _LOG.warning("preset %s is not usable: %s", name, message)
            broken.append({"preset": name, "error": message, "shipped": True})
            continue
        entry["shipped"] = True
        presets.append(entry)

    # Each user preset as it would apply, so hovering one previews it too.
    for name in _named_files(paths.config, "presets", ".toml"):
        try:
            preset = _read_preset(paths, name)
            wallpaper, _ = _prune(preset.wallpaper, preset.screens)
            entry = _entry(
                resolve(paths, preset.base, wallpaper, preset.overrides).state
            )
        except ThemeError as error:
            _LOG.warning("preset %s is not usable: %s", name, error)
            broken.append({"preset": name, "error": str(error), "shipped": False})
            continue
        entry["preset"] = name
        entry["shipped"] = False
        presets.append(entry)
    return presets, broken


def _schemes(paths: Paths) -> list[dict[str, Any]]:
    shipped = set(_named_files(paths.root, "schemes", ".json", required=True))
    user = set(_named_files(paths.config, "schemes", ".json"))
    out: list[dict[str, Any]] = []
    for name in sorted(shipped | user):
        root, relative = scheme_location(paths, name)
        try:
            scheme = _scheme(root, relative, required=root == paths.root)
            colors = scheme_colors(scheme)
        except ThemeError:
            _LOG.warning(
                "scheme %s does not resolve; leaving it out of the catalogue", name
            )
            continue
        variant = scheme.get("variant")
        out.append(
            {
                "scheme": name,
                "variant": "dark" if variant is None else variant,
                "user": name in user,
                "palette": scheme.get("palette", {}),
                "colors": colors,
            }
        )
    return out


def _wallpapers(paths: Paths) -> list[dict[str, Any]]:
    """Only wallpapers on this machine: nothing listed that cannot be applied at once."""
    manifest = read_manifest(paths)
    out: list[dict[str, Any]] = []
    for wallpaper in sorted(manifest):
        image = wallpaper_file(paths, wallpaper)
        if image is None:
            continue
        meta = manifest[wallpaper]
        relative = str(PurePath(image).relative_to(paths.home))
        colours = palette.Palette()
        try:
            data = files.read_capped(paths.home, relative, _MAX_SOURCE)
            if data is not None:
                colours = palette.of(data)
        except (ThemeError, OSError, ValueError) as error:
            _LOG.debug("no palette for %s: %s", wallpaper, error)
        out.append(
            {
                "id": wallpaper,
                "path": image,
                "themes": meta.get("themes", []),
                "attribution": meta.get("attribution", ""),
                "tags": meta.get("tags", []),
                "colors": colours.colors,
                "color_names": colours.names,
            }
        )
    return out


def build(
    paths: Paths,
    overrides: Mapping[str, Any],
    *,
    generated_at: str | None = None,
) -> Write:
    """Resolve everything.

    A preset that does not resolve is listed as broken rather than failing the
    build: one unusable preset must not cost the others.
    """
    presets, broken = _presets(paths, overrides)
    wallpapers = _wallpapers(paths)
    document = {
        "schema": SCHEMA,
        "generated_at": generated_at if generated_at is not None else now_utc(),
        "presets": presets,
        "schemes": _schemes(paths),
        "wallpapers": wallpapers,
        "broken": broken,
        "overrides": overrides,
    }
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    loc = Loc("state", "themes.json")
    return Write(loc, join(paths.state, "themes.json"), text.encode(), MODE)


def _newer(path: str, at: int, *, walk: bool) -> bool:
    try:
        meta = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    if meta.st_mtime_ns > at:
        return True
    if walk and os.path.isdir(path):
        for directory, names, leaves in os.walk(path):
            for name in (*names, *leaves):
                try:
                    if os.lstat(join(directory, name)).st_mtime_ns > at:
                        return True
                except FileNotFoundError:
                    continue
    return False


def stale(paths: Paths) -> bool:
    """Whether the catalogue is older than anything it derives from.

    A stale one lists presets and wallpapers that no longer exist.
    """
    try:
        at = os.stat(join(paths.state, "themes.json")).st_mtime_ns
    except (FileNotFoundError, NotADirectoryError):
        return True
    sources = [
        join(paths.root, "presets"),
        join(paths.root, "schemes"),
        join(paths.config, "schemes"),
        join(paths.root, "assets/wallpapers.json"),
        join(paths.config, "local.toml"),
        join(paths.config, "presets"),
        join(paths.home, ".local/share/wallpapers"),
    ]
    return any(_newer(source, at, walk=True) for source in sources)
