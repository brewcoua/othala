"""`local.toml`, read as an editable document."""

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import Table
from tomlkit.toml_document import TOMLDocument

from . import _theme_files
from .modules import ModuleError
from .paths import Paths

HEADER = (
    "# othala machine configuration (config repo SPECS.md §9).\n"
    '# The [overrides] sections below are written by "othala theme set".\n'
)


def read(paths: Paths) -> tuple[TOMLDocument, bool]:
    """The document, and whether the file exists: a new one starts with `HEADER`."""
    text = _theme_files.read(paths.config, "local.toml")
    try:
        return tomlkit.parse((text or "").removeprefix("﻿")), text is not None
    except TOMLKitError as error:
        raise ModuleError(
            f"could not read {paths.local_toml}; "
            f"see config repo SPECS.md §9 for the supported syntax: {error}"
        ) from error


def parse(text: str) -> TOMLDocument:
    return tomlkit.parse(text)


def render(document: TOMLDocument, exists: bool) -> str:
    return ("" if exists else HEADER) + document.as_string()


def put(document: TOMLDocument, path: list[str], value: list[str]) -> None:
    """Set a list at a path of tables, making the tables as needed.

    The rest of the file, comments included, stays as it is. A table made
    here that only holds subtables prints no header of its own.
    """
    *tables, last = path
    table: TOMLDocument | Table = document
    made = False
    for depth, name in enumerate(tables):
        sub = table.get(name)
        if not isinstance(sub, Table):
            if name in table:
                del table[name]
            if not made:
                table.add(tomlkit.nl())
            made = True
            sub = tomlkit.table(is_super_table=depth < len(tables) - 1)
            table.add(name, sub)
        table = sub
    table[last] = value
