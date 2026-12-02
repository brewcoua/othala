"""Read `assets/wallpapers.json`, checked against the Rust manifest struct."""

from typing import Any

from ..paths import Paths
from ..sysio import rooted as files
from ..sysio.jsondoc import (
    _MISSING,
    _check_fields,
    _check_string,
    _invalid_type,
    _read_json,
    _required,
)
from ..sysio.rooted import ThemeError

_META_FIELDS = (
    "source_url",
    "sha256",
    "bytes",
    "themes",
    "attribution",
    "tags",
    "name",
)


def read_manifest(paths: Paths) -> dict[str, Any]:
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
        raise ThemeError(f"{shown} is not a wallpaper manifest: {error}") from error
    return value
