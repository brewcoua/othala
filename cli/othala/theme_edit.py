"""What `theme set`, `theme unset`, `scheme set` and `preset save` change, before it is written.

Overrides are the `[overrides]` sections of local.toml (config repo SPECS.md §9):
`scheme`, `shape.blur`, `shape.radius`, `colors.primary`. A value that parses
as JSON is stored as that type, so `false` is a boolean and `4` a number;
anything else is a string, which is what makes `#ff0066` and a scheme name work.
"""

import json
import re
from typing import Any

from . import theme_local
from ._theme_files import ThemeError, UsageError
from .resolve import ROLES, is_hex

_PRESET_HEADER = (
    '# othala preset (config repo SPECS.md §9), written by "othala preset save".\n'
)


def _check_key(key: str) -> None:
    """`*[!a-z0-9_.]* | .* | *. | *..*` are not keys."""
    if (
        not re.fullmatch(r"[a-z0-9_.]+", key)
        or key.startswith(".")
        or key.endswith(".")
        or ".." in key
    ):
        raise ThemeError(f"not an override key: {key} (see config repo SPECS.md §9)")


def _value(text: str) -> Any:
    def invalid(token: str) -> None:
        raise ValueError(token)

    try:
        return json.loads(text, parse_constant=invalid)
    except (ValueError, RecursionError):
        return text


def set_overrides(overrides: dict[str, Any], pairs: list[str]) -> None:
    """`theme set <key> <value> [<key> <value>…]`, applied to `overrides`."""
    if len(pairs) < 2 or len(pairs) % 2:
        raise UsageError("usage: othala theme set <key> <value> [<key> <value>…]")
    for key, text in zip(pairs[::2], pairs[1::2], strict=True):
        _check_key(key)
        if key == "layout" or key.startswith("layout."):
            raise ThemeError(f"not an override key: {key} (the layout moved to Plasma)")
        *parents, last = key.split(".")
        table = overrides
        for name in parents:
            # jq's setpath: a scalar in the way is replaced by a table.
            if not isinstance(table.get(name), dict):
                table[name] = {}
            table = table[name]
        table[last] = _value(text)
    _check(overrides)


def unset_overrides(overrides: dict[str, Any], keys: list[str]) -> None:
    """`theme unset <key>…`, applied to `overrides`.

    Dropping the last key of a table drops the table, which would otherwise be
    written back as a header with nothing under it.
    """
    if not keys:
        raise UsageError("usage: othala theme unset <key>… | --all")
    for key in keys:
        *parents, last = key.split(".")
        table: Any = overrides
        for name in parents:
            table = table.get(name) if isinstance(table, dict) else None
            if not isinstance(table, dict):
                break
        else:
            table.pop(last, None)
        for name in [
            k for k, v in overrides.items() if v == {} and isinstance(v, dict)
        ]:
            del overrides[name]


def _check(overrides: dict[str, Any]) -> None:
    """Scalars and flat arrays, and one level of tables: what TOML's `[overrides]` and `[overrides.<key>]` hold."""

    def fine(value: Any) -> bool:
        if isinstance(value, dict):
            return all(
                not isinstance(v, dict) and v is not None for v in value.values()
            )
        return value is not None

    if not all(fine(v) for v in overrides.values()):
        raise ThemeError(
            "overrides must be scalars, flat arrays or one level of tables (config repo SPECS.md §9)",
            "run othala theme unset <key> for the one just set",
        )


def set_roles(scheme: dict[str, Any], pairs: list[str]) -> None:
    """`scheme set <name> <role> <value> [<role> <value>…]`: a role takes `#rrggbb` or a palette key.

    Nothing changes unless every pair is good.
    """
    if len(pairs) < 2 or len(pairs) % 2:
        raise UsageError(
            "usage: othala scheme set <name> <role> <value> [<role> <value>…]"
        )
    palette = scheme.setdefault("palette", {})
    for role, value in zip(pairs[::2], pairs[1::2], strict=True):
        if role not in ROLES:
            raise ThemeError(
                f"{role} is not a colour role (see docs/cli.md for the 34 roles)"
            )
        if not is_hex(value) and value not in palette:
            raise ThemeError(
                f"{value} is neither #rrggbb nor a palette key of this scheme"
            )
    roles = scheme.setdefault("roles", {})
    for role, value in zip(pairs[::2], pairs[1::2], strict=True):
        roles[role] = value


def render_scheme(scheme: dict[str, Any]) -> str:
    """A scheme as Rust writes it: the fields it has, in order, `palette` and `roles` always."""
    fields = {
        name: scheme[name]
        for name in ("name", "variant", "description")
        if scheme.get(name) is not None
    }
    fields["palette"] = scheme.get("palette", {})
    fields["roles"] = scheme.get("roles", {})
    return json.dumps(fields, indent=2, ensure_ascii=False) + "\n"


def render_preset(
    base: str,
    wallpaper: str | None,
    screens: dict[str, str],
    overrides: dict[str, Any],
) -> str:
    """A user preset (config repo SPECS.md §9) as `preset save` writes it."""
    text = _PRESET_HEADER + f"preset = {theme_local.toml_value(base)}\n"
    if wallpaper is not None:
        text += f"wallpaper = {theme_local.toml_value(wallpaper)}\n"
    if screens:
        text += "\n[screens]\n" + "".join(
            f"{theme_local.key(k)} = {theme_local.toml_value(v)}\n"
            for k, v in screens.items()
        )
    return text + theme_local.sections(overrides)
