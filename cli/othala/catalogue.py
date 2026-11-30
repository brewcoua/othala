"""The catalogue, `~/.local/state/othala/themes.json` (docs/cli.md#the-catalogue).

Every shipped and user preset resolved as though it had been applied, every
scheme's colours, every wallpaper on this machine, and the overrides in force.

`othala wallpaper list` matches on the wallpapers' colours from it, which are
worked out from each image's thumbnail once, as the catalogue is built.
"""

import json
import logging
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass, field
from os.path import join
from pathlib import PurePath
from typing import Any

from . import _theme_files as files
from . import palette, thumbs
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


@dataclass
class Index:
    """The catalogue, and the cache writes (thumbnails) it relies on."""

    file: Write
    cache: list[Write] = field(default_factory=list)


def _locate(paths: Paths, path: str) -> tuple[str, str] | None:
    """The root an absolute path falls under, most specific first, and what is below it."""
    roots = (paths.home, paths.root, paths.state, paths.cache, paths.config, paths.data)
    candidates = [
        root for root in (*roots, "/etc") if PurePath(path).is_relative_to(root)
    ]
    if not candidates:
        return None
    root = max(candidates, key=lambda root: len(PurePath(root).parts))
    return root, str(PurePath(path).relative_to(root))


class _Thumbs:
    """Thumbnails asked for more than once are made once."""

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.made: dict[str, str | None] = {}
        self.writes: list[Write] = []

    def _plan(self, wallpaper: str, root: str, relative: str) -> str | None:
        paths = self.paths
        dest = thumbs.loc(wallpaper)
        shown = join(paths.cache, dest.rel)
        try:
            source = files.metadata(root, relative)
            if source is None or not stat.S_ISREG(source.st_mode):
                raise ThemeError("source is not a file")
            have = files.metadata(paths.cache, dest.rel)
            if (
                have is not None
                and stat.S_ISREG(have.st_mode)
                and have.st_mtime_ns > source.st_mtime_ns
            ):
                return shown
            data = files.read_capped(root, relative, thumbs.MAX_SOURCE)
            if data is None:
                raise ThemeError("source vanished")
            self.writes.append(Write(dest, shown, thumbs.render(data), MODE))
        except (ThemeError, OSError, ValueError, IndexError) as error:
            # A thumbnail that cannot be made is not an error.
            _LOG.debug("no thumbnail for %s: %s", wallpaper, error)
            return None
        return shown

    def get(self, wallpaper: str, source: tuple[str, str]) -> str | None:
        if wallpaper not in self.made:
            self.made[wallpaper] = self._plan(wallpaper, *source)
        return self.made[wallpaper]

    def palette(self, wallpaper: str) -> palette.Palette | None:
        """The colours of a thumbnail `get` has made or found: from the write still to happen, or else from the file."""
        dest = thumbs.loc(wallpaper)
        pending = next((write for write in self.writes if write.loc == dest), None)
        try:
            data = (
                pending.content
                if pending is not None
                else files.read_capped(self.paths.cache, dest.rel, 16 << 20)
            )
            return None if data is None else palette.of(data)
        except (ThemeError, OSError, ValueError) as error:
            # Nor is a thumbnail with no palette.
            _LOG.debug("no palette for %s: %s", wallpaper, error)
            return None


def _entry(paths: Paths, made: _Thumbs, state: State) -> dict[str, Any]:
    """A resolved state as the catalogue lists it, without its stamp and with its wallpaper's thumbnail."""
    picture = state["wallpaper"]
    source = _locate(paths, picture["path"]) if picture["path"] is not None else None
    thumb = (
        made.get(picture["id"], source)
        if source is not None and picture["id"] is not None
        else None
    )
    entry = {k: v for k, v in state.items() if k not in ("applied_at", "schema")}
    entry["wallpaper"] = {**picture, "thumb": thumb}
    return entry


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


def _presets(
    paths: Paths, made: _Thumbs, overrides: Mapping[str, Any]
) -> tuple[list, list]:
    presets: list[dict[str, Any]] = []
    broken: list[dict[str, Any]] = []
    for name in shipped_names(paths):
        try:
            entry = _entry(paths, made, resolve(paths, name, None, overrides).state)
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
                paths,
                made,
                resolve(paths, preset.base, wallpaper, preset.overrides).state,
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


def _wallpapers(paths: Paths, made: _Thumbs) -> list[dict[str, Any]]:
    """Only wallpapers on this machine: nothing listed that cannot be applied at once."""
    manifest = read_manifest(paths)
    out: list[dict[str, Any]] = []
    for wallpaper in sorted(manifest):
        image = wallpaper_file(paths, wallpaper)
        if image is None:
            continue
        meta = manifest[wallpaper]
        source = _locate(paths, image)
        thumb = made.get(wallpaper, source) if source is not None else None
        colours = made.palette(wallpaper) if thumb is not None else None
        colours = colours or palette.Palette()
        out.append(
            {
                "id": wallpaper,
                "path": image,
                "thumb": thumb,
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
) -> Index:
    """Resolve everything.

    A preset that does not resolve is listed as broken rather than failing the
    build: one unusable preset must not cost the others.
    """
    made = _Thumbs(paths)
    presets, broken = _presets(paths, made, overrides)
    wallpapers = _wallpapers(paths, made)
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
    cache = list({write.loc: write for write in reversed(made.writes)}.values())[::-1]
    return Index(
        Write(loc, join(paths.state, "themes.json"), text.encode(), MODE), cache
    )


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
