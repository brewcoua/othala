"""Edit `local.toml` the way Rust does, for `[overrides]` and `preset` (config repo SPECS.md §9).

Rust parses the file with `toml_edit`, so everything the user wrote stays as
written: comments, blank lines, order. tomlkit attaches the comments and blank
lines in front of a header to the table before it, `toml_edit` to the header
itself, and where they land decides the bytes of the result. So the file is
read here as `toml_edit` reads it: root entries, then sections, each
carrying the blank and comment lines in front of it.

Only what `othala` edits is understood: `preset` (or the old `theme`), the
`[overrides]` table and its `[overrides.<name>]` tables, dotted keys included.
Everything else is kept as text. An `overrides` that is not a table (an inline
table, an array of tables, a value) is replaced by a table, as Rust does.
"""

import json
import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ._theme_files import ThemeError

HEADER = (
    "# othala machine configuration (config repo SPECS.md §9).\n"
    '# The [overrides] sections below are written by "othala theme set".\n'
)


# --- values, as toml_edit writes them -------------------------------------


def _string(value: str) -> str:
    controls = any(c in "\x7f" or (c < " " and c not in "\t\n") for c in value)
    backslash = "\\" in value
    newline = "\n" in value
    singles = max((len(m) for m in re.findall(r"'+", value)), default=0)
    doubles = max((len(m) for m in re.findall(r'"+', value)), default=0)
    if not (controls or backslash or doubles or newline):
        return f'"{_escape(value, False)}"'
    if not (controls or singles or newline):
        return f"'{value}'"
    lead = "\n" if newline else ""
    if not (controls or backslash or doubles > 2):
        return f'"""{lead}{_escape(value, True)}"""'
    if not (controls or singles > 2):
        return f"'''{lead}{value}'''"
    return (
        f'"""{lead}{_escape(value, True)}"""'
        if newline
        else f'"{_escape(value, False)}"'
    )


def _escape(value: str, multiline: bool) -> str:
    out: list[str] = []
    quotes = 0
    for c in value:
        quotes = quotes + 1 if c == '"' else 0
        named = {"\b": "\\b", "\t": "\\t", "\f": "\\f", "\r": "\\r", "\\": "\\\\"}
        if c == '"' and quotes > (2 if multiline else 0):
            out.append('\\"')
        elif c in named:
            out.append(named[c])
        elif c == "\n":
            out.append("\n" if multiline else "\\n")
        elif c < " " or c == "\x7f":
            out.append(f"\\u{ord(c):04X}")
        else:
            out.append(c)
    return "".join(out)


def key(name: str) -> str:
    """A key as TOML writes it: bare when it can be."""
    if name and re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return name
    controls = any(c == "\x7f" or (c < " " and c != "\t") for c in name)
    if not (controls or "\\" in name or '"' in name):
        return f'"{name}"'
    if not (controls or "'" in name):
        return f"'{name}'"
    return f'"{_escape(name, False)}"'


def _float(value: float) -> str:
    if value == 0:
        return "-0.0" if str(value).startswith("-") else "0.0"
    # Rust prints 12.0 as `12` and the writer adds the `.0`.
    text = format(Decimal(repr(value)), "f").removesuffix(".0")
    return text + ".0" if value % 1 == 0 else text


def toml_value(value: Any) -> str:
    """A JSON value as `toml_edit` prints a fresh one."""
    if value is None:
        raise ThemeError("TOML has no null")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value) if -(2**63) <= value < 2**63 else _float(float(value))
    if isinstance(value, float):
        return _float(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    inner = ", ".join(f"{key(k)} = {toml_value(v)}" for k, v in value.items())
    return "{ " + inner + " }" if inner else "{}"


def sections(new: dict[str, Any]) -> str:
    """`[overrides]` and `[overrides.*]` as a new file writes them, after a blank line; nothing when there are none."""
    if not new:
        return ""
    lines: list[str] = []
    flat = {k: v for k, v in new.items() if not isinstance(v, dict)}
    if flat:
        lines.append("[overrides]")
        lines.extend(f"{key(k)} = {toml_value(v)}" for k, v in flat.items())
    for name, table in new.items():
        if not isinstance(table, dict):
            continue
        if lines:
            lines.append("")
        lines.append(f"[overrides.{key(name)}]")
        lines.extend(f"{key(k)} = {toml_value(v)}" for k, v in table.items())
    return "\n" + "".join(f"{line}\n" for line in lines)


# --- the file as toml_edit sees it ----------------------------------------


@dataclass
class _Entry:
    prefix: str
    name: tuple[str, ...]
    text: str  # from the key to the line end, newline included


@dataclass
class _Section:
    prefix: str | None  # None: the default decor, a blank line unless first
    path: tuple[str, ...]
    header: str
    entries: list[_Entry] = field(default_factory=list)
    new: bool = False


@dataclass
class _Doc:
    entries: list[_Entry] = field(default_factory=list)
    sections: list[_Section] = field(default_factory=list)
    trailing: str = ""

    def overrides(self) -> list[_Section]:
        return [s for s in self.sections if s.path[:1] == ("overrides",)]


def _skip_string(line: str, at: int, state: str | None) -> tuple[int, str | None]:
    """Walk through string text from `at`; the open delimiter (or None once closed) and where we stopped."""
    while at < len(line):
        if state in ('"""', "'''"):
            if line.startswith(state, at):
                return at + 3, None
            at += 2 if state == '"""' and line[at] == "\\" else 1
        elif state == '"':
            if line[at] == "\\":
                at += 2
            elif line[at] == '"':
                return at + 1, None
            else:
                at += 1
        elif state == "'":
            if line[at] == "'":
                return at + 1, None
            at += 1
        else:
            return at, None
    return at, state


def _scan_line(line: str, state: str | None, depth: int) -> tuple[str | None, int]:
    at = 0
    if state is not None:
        at, state = _skip_string(line, 0, state)
    while state is None and at < len(line):
        c = line[at]
        if c == "#":
            break
        if c in "\"'":
            state = c * 3 if line.startswith(c * 3, at) else c
            at, state = _skip_string(line, at + len(state), state)
            continue
        if c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        at += 1
    return state, depth


def _chain(text: str) -> tuple[str, ...]:
    try:
        value = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return ()
    path: list[str] = []
    while isinstance(value, dict) and len(value) == 1:
        name = next(iter(value))
        path.append(name)
        value = value[name]
        if isinstance(value, list) and value:
            value = value[0]
    return tuple(path)


def _entry_name(head: str) -> tuple[str, ...]:
    return _chain(head.strip() + " = 0") or (head.strip(),)


def _parse(text: str) -> _Doc:
    doc = _Doc()
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    pending = ""
    current: _Section | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            pending += line + "\n"
            i += 1
            continue
        state, depth = _scan_line(line, None, 0)
        block = [line]
        while (state is not None or depth > 0) and i + 1 < len(lines):
            i += 1
            block.append(lines[i])
            state, depth = _scan_line(lines[i], state, depth)
        i += 1
        body = "\n".join(block) + "\n"
        if stripped.startswith("[["):
            current = _Section(pending, ("[[]]", *_chain(body)), body)
            doc.sections.append(current)
        elif stripped.startswith("["):
            current = _Section(pending, _chain(body), body)
            doc.sections.append(current)
        else:
            head = re.split(r"(?<![\\])=", body, maxsplit=1)[0]
            entry = _Entry(pending, _entry_name(head), body)
            (current.entries if current else doc.entries).append(entry)
        pending = ""
    doc.trailing = pending
    return doc


def _drop_replaced(doc: _Doc) -> int | None:
    """Drop an `overrides` that is not a table; where its table goes: before every
    other table for a root key, in the array's place for an array of tables."""
    slot = 0 if any(e.name == ("overrides",) for e in doc.entries) else None
    doc.entries[:] = [e for e in doc.entries if e.name != ("overrides",)]
    arrays = [s for s in doc.sections if s.path[:2] == ("[[]]", "overrides")]
    if arrays:
        slot = doc.sections.index(arrays[0])
        # The tables below an array of tables belong to its last element.
        doc.sections[:] = [
            s for s in doc.sections if s not in arrays and s.path[:1] != ("overrides",)
        ]
    return slot


# --- editing ---------------------------------------------------------------


def _value_span(text: str) -> tuple[int, int]:
    """Where the value of `key = value # comment` starts and ends."""
    eq = re.search(r"(?<![\\])=", text)
    start = eq.end() if eq else 0
    while text[start] in " \t":
        start += 1
    state, depth = None, 0
    at = start
    if text[at] in "\"'":
        state = text[at] * 3 if text.startswith(text[at] * 3, at) else text[at]
        at, _ = _skip_string(text, at + len(state), state)
        return start, at
    if text[at] in "[{":
        while at < len(text):
            c = text[at]
            if c in "\"'":
                state = c * 3 if text.startswith(c * 3, at) else c
                at, _ = _skip_string(text, at + len(state), state)
                continue
            depth += c in "[{"
            depth -= c in "]}"
            at += 1
            if depth == 0:
                break
        return start, at
    while at < len(text) and text[at] not in " \t#\n":
        at += 1
    return start, at


def _entry_json(entry: _Entry) -> Any:
    value: Any = tomllib.loads(entry.text)
    for name in entry.name:
        value = value[name]
    return value


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _revalue(entry: _Entry, value: Any) -> None:
    """Only the value is new: the decor around the old one, a comment after it, stays."""
    start, end = _value_span(entry.text)
    entry.text = entry.text[:start] + toml_value(value) + entry.text[end:]


def _new(name: tuple[str, ...], value: Any) -> _Entry:
    dotted = ".".join(key(part) for part in name)
    return _Entry("", name, f"{dotted} = {toml_value(value)}\n")


def _grouped(entries: list[_Entry], base: tuple[str, ...]) -> list[_Entry]:
    """The keys of a dotted table together, at its first, as toml_edit prints them."""
    out: list[_Entry] = []
    done: set[tuple[str, ...]] = set()
    for entry in entries:
        head = entry.name[: len(base) + 1]
        if entry.name[: len(base)] != base or len(entry.name) <= len(head):
            out.append(entry)
        elif head not in done:
            done.add(head)
            out.extend(
                _grouped([e for e in entries if e.name[: len(head)] == head], head)
            )
    return out


def _sync_entries(
    entries: list[_Entry], want: dict[str, Any], base: tuple[str, ...]
) -> None:
    """Make the table at `base` (dotted keys included) hold `want`, keeping what is
    unchanged in place and putting a new key after the table's last.

    A value over a dotted table takes the place of its first key. A table over a
    value is the caller's, which writes it as a section."""

    def inside(e: _Entry) -> bool:
        return e.name[: len(base)] == base and len(e.name) > len(base)

    # A table keeps its place among the keys when its first one goes.
    entries[:] = _grouped(entries, base)
    entries[:] = [e for e in entries if not inside(e) or e.name[len(base)] in want]
    for name, value in want.items():
        full = (*base, name)
        found = [e for e in entries if e.name[: len(full)] == full]
        if isinstance(value, dict):
            if any(len(e.name) > len(full) for e in found):
                _sync_entries(entries, value, full)
            else:
                entries[:] = [e for e in entries if e not in found]
        elif not found:
            last = [i for i, e in enumerate(entries) if inside(e)]
            entries.insert(
                last[-1] + 1 if base and last else len(entries), _new(full, value)
            )
        elif found[0].name == full:
            if not _same(_entry_json(found[0]), value):
                _revalue(found[0], value)
        else:
            at = entries.index(found[0])
            entries[:] = [e for e in entries if e not in found]
            entries.insert(at, _new(full, value))


def _set_preset(doc: _Doc, base: str | None) -> None:
    legacy = next((e for e in doc.entries if e.name == ("theme",)), None)
    if legacy is not None:
        doc.entries.remove(legacy)
        if not any(e.name == ("preset",) for e in doc.entries):
            legacy.name = ("preset",)
            legacy.text = re.sub(r"^(\"theme\"|'theme'|theme)", "preset", legacy.text)
            doc.entries.append(legacy)
    if base is None:
        return
    for entry in doc.entries:
        if entry.name == ("preset",):
            _revalue(entry, base)
            return
    # A file of only comments: they stay in front of its first key.
    lead = doc.trailing if not doc.entries and not doc.sections else ""
    if lead:
        doc.trailing = ""
    doc.entries.append(_Entry(lead, ("preset",), f"preset = {toml_value(base)}\n"))


def _take_lead(doc: _Doc) -> str:
    """What precedes the first [overrides…] header is the end of the rest of
    the file (its header comment, typically), not part of the overrides: it
    stays in front of whichever header comes first now, or at the end."""
    found = doc.overrides()
    if not found:
        return ""
    lead = found[0].prefix or ""
    found[0].prefix = "\n"
    return lead


def _sync(doc: _Doc, want: dict[str, Any], slot: int | None) -> None:
    """Make the overrides tables hold exactly `want`, keeping what is unchanged in place.

    `slot` is where a table replacing a table-less `overrides` goes."""
    found = doc.overrides()
    top = next((s for s in found if s.path == ("overrides",)), None)
    # `overrides.shape.radius = 4` at the root: the table is made of root keys.
    dotted = any(e.name[:1] == ("overrides",) for e in doc.entries)
    # New tables go after the last overrides table, or where the old block
    # stood when none is left, or at the end of the file.
    if found:
        block_at = doc.sections.index(found[0])
    elif dotted:
        block_at = 0
    else:
        block_at = len(doc.sections) if slot is None else slot
    for section in found:
        name = section.path[1] if len(section.path) > 1 else None
        wanted = name is not None and isinstance(want.get(name), dict)
        # A value over a table drops the table; a table is kept only if wanted.
        # One under it (no override has any) stays while its key is wanted, as
        # Rust leaves it for the apply to refuse.
        deeper = len(section.path) > 2 and not (
            wanted and section.path[2] in want[name]
        )
        if section is not top and (not wanted or deeper):
            doc.sections.remove(section)
    rest = [s for s in found if s in doc.sections]

    def after_block() -> int:
        # A new table has no position: it sorts with the last table visited
        # before it, which is the last table below `[overrides]`, else its own.
        below = [s for s in rest if len(s.path) == 2]
        last = below[-1] if below else top if top in rest else None
        return doc.sections.index(last) + 1 if last else block_at

    def below(name: str) -> bool:
        # A dotted table of values has no section of its own.
        where = doc.entries if dotted else top.entries if top else []
        prefix = ("overrides", name) if dotted else (name,)
        return any(
            e.name[: len(prefix)] == prefix and len(e.name) > len(prefix) for e in where
        )

    flat = {k: v for k, v in want.items() if not isinstance(v, dict)}
    if dotted:
        _sync_entries(doc.entries, want, ("overrides",))
    else:
        if flat and top is None:
            # Brand new, or an implicit table that has only tables so far and
            # now has values: its header prints in front of the first table.
            first = next((s for s in rest), None)
            top = _Section(
                None if found else "\n",
                ("overrides",),
                "[overrides]\n",
                new=first is None,
            )
            doc.sections.insert(
                doc.sections.index(first) if first else after_block(), top
            )
            if first is None:
                rest.append(top)
        if top is not None:
            _sync_entries(top.entries, want, ())

    for name, table in want.items():
        if not isinstance(table, dict) or below(name):
            continue
        sub = next((s for s in rest if s.path == ("overrides", name)), None)
        if sub is None:
            sub = _Section(
                "\n", ("overrides", name), f"[overrides.{key(name)}]\n", new=True
            )
            doc.sections.insert(after_block(), sub)
            rest.append(sub)
        _sync_entries(sub.entries, table, ())
    if top is not None and not top.entries:
        # Only tables below it: no header of its own.
        doc.sections.remove(top)


def _render(doc: _Doc) -> str:
    out = []
    printed = bool(doc.entries)
    for entry in doc.entries:
        out.append(entry.prefix + entry.text)
    for section in doc.sections:
        prefix = section.prefix
        if prefix is None:
            prefix = "" if not printed else "\n"
        printed = True
        out.append(prefix + section.header)
        out.extend(entry.prefix + entry.text for entry in section.entries)
    out.append(doc.trailing)
    return "".join(out)


def render(text: str | None, new: dict[str, Any], base: str | None) -> str:
    """local.toml with its overrides replaced by `new`, and `preset` pointed at `base` when given."""
    if text is None:
        preset = "" if base is None else f"preset = {toml_value(base)}\n"
        return HEADER + preset + sections(new)
    doc = _parse(text.removeprefix("﻿"))
    _set_preset(doc, base)
    slot = _drop_replaced(doc)
    lead = _take_lead(doc)
    if not new:
        for section in doc.overrides():
            doc.sections.remove(section)
        doc.entries[:] = [e for e in doc.entries if e.name[:1] != ("overrides",)]
        doc.trailing += lead
    else:
        _sync(doc, new, slot)
        if lead:
            first = _first_header(doc)
            if first is not None:
                first.prefix = lead
    return _render(doc).rstrip() + "\n"


def _first_header(doc: _Doc) -> _Section | None:
    """The overrides header that comes first among those that were in the file; else the table's own."""
    # `[overrides]` with only dotted tables is implicit: it prints a header but cannot hold the lead.
    found = [
        s
        for s in doc.overrides()
        if s.path != ("overrides",) or any(len(e.name) == 1 for e in s.entries)
    ]
    old = [s for s in found if not s.new]
    if old:
        return old[0]
    return next((s for s in found if s.path == ("overrides",)), None)
