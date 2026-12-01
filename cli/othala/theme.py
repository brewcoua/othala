"""JSON reading and name checks shared by the manifest, merge and doctor readers."""

import json
import math
import re

from . import _theme_files as files
from ._theme_files import ThemeError

_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_MISSING = object()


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


def _check_fields(document: dict, allowed: tuple[str, ...]) -> None:
    for key in document:
        if key not in allowed:
            fields = ", ".join(f"`{field}`" for field in allowed)
            raise ValueError(f"unknown field `{key}`, expected one of {fields}")


def _required(document: dict, *keys: str) -> None:
    for key in keys:
        if key not in document:
            raise ValueError(f"missing field `{key}`")
