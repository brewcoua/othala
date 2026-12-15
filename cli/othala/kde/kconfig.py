"""KConfig fragments: set keys in an rc file and leave the rest of it alone.

A small line-based model; values are carried as written, never interpreted.
"""

from collections.abc import Callable
from dataclasses import dataclass

from ..paths import PathError

SHORTCUTS = ".config/kglobalshortcutsrc"


class KconfigError(PathError):
    """A fragment or an rc file KConfig would misread."""


@dataclass(frozen=True)
class Entry:
    """One `key=value` of a fragment, in its group."""

    group: tuple[str, ...]
    key: str
    value: str

    @property
    def id(self) -> str:
        """The key as `[merge.keep]` names it: `[Group][Sub] key`."""
        return f"{_group_name(self.group)} {self.key}"


def _group_name(group: tuple[str, ...] | list[str]) -> str:
    return "".join(f"[{g}]" for g in group)


def rust_lines(text: str) -> list[str]:
    """`str::lines`: split at `\\n`, drop a `\\r` before it, keep a bare final `\\r`."""
    parts = text.split("\n")
    last = parts.pop()
    lines = [p.removesuffix("\r") for p in parts]
    if last:
        lines.append(last)
    return lines


def _is_flags(text: str) -> bool:
    """`$i`, `$e`, `$d` or `$a` and their combinations."""
    return text.startswith("$") and len(text) > 1 and all(c in "aide" for c in text[1:])


def _header(line: str) -> tuple[list[str], str | None] | None:
    """The group path of a header line, and its `$` flags (a last `[$i]` segment)."""
    line = line.rstrip()
    if not (line.startswith("[") and line.endswith("]")) or len(line) < 2:
        return None
    path = line[1:-1].split("][")
    flags = path[-1] if _is_flags(path[-1]) else None
    if flags is not None:
        path.pop()
    return path, flags


@dataclass(frozen=True)
class _KeyLine:
    base: str
    suffix: str | None
    eq: int


def _key_line(line: str) -> _KeyLine | None:
    stripped = line.lstrip()
    if not stripped or stripped.startswith(("#", "[")):
        return None
    eq = line.find("=")
    if eq < 0:
        return None
    raw = line[:eq].strip()
    if not raw:
        return None
    if raw.endswith("]") and (at := raw[:-1].rfind("[")) >= 0:
        return _KeyLine(raw[:at], raw[at + 1 : -1], eq)
    return _KeyLine(raw, None, eq)


def parse(shown: str, text: str) -> list[Entry]:
    """The entries of a fragment. `shown` names the file in errors."""
    out: list[Entry] = []
    group: tuple[str, ...] | None = None
    for number, line in enumerate(rust_lines(text), 1):
        where = f"{shown}:{number}"
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue
        if trimmed.startswith("["):
            parsed = _header(trimmed)
            if parsed is None:
                raise KconfigError(f"{where}: malformed group header")
            path, flags = parsed
            if flags is not None:
                raise KconfigError(f"{where}: `$` flags are not allowed in a fragment")
            if any(not s or "[" in s or "]" in s for s in path):
                raise KconfigError(f"{where}: malformed group header")
            group = tuple(path)
            continue
        if "=" not in line:
            raise KconfigError(f"{where}: not a `key=value` line")
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise KconfigError(f"{where}: empty key")
        if "[" in key or "]" in key:
            raise KconfigError(
                f"{where}: `{key}` is a localised or flagged key, which is not allowed in a fragment"
            )
        if group is None:
            raise KconfigError(f"{where}: `{key}` is outside any group")
        out.append(Entry(group, key, value.lstrip()))
    return out


def _immutable(shown: str, entry: Entry) -> KconfigError:
    return KconfigError(
        f"{shown}: `{entry.key}` in {_group_name(entry.group)} is immutable (`$i`), "
        "KConfig would ignore the write",
        "remove the `$i` marker from the file, or the key from the module's fragment",
    )


def _locate(
    shown: str, lines: list[str], entry: Entry
) -> tuple[int | None, int | None]:
    """The line of the entry's key in its group, and where a new key of the group goes."""
    key: int | None = None
    after: int | None = None
    inside = False
    for i, line in enumerate(lines):
        if (parsed := _header(line)) is not None:
            path, flags = parsed
            inside = tuple(path) == entry.group
            if inside:
                if flags is not None and "i" in flags:
                    raise _immutable(shown, entry)
                after = i
        elif inside and (k := _key_line(line)) is not None:
            after = i
            # `key[$e]` is the same key with a flag; `key[fr]` is another key.
            if k.base == entry.key and (k.suffix is None or _is_flags(k.suffix)):
                if k.suffix is not None and "i" in k.suffix:
                    raise _immutable(shown, entry)
                if key is None:
                    key = i
    return key, after


def _split_shortcut(value: str) -> tuple[str, ...]:
    """Split `current,default,label` on the first two unescaped commas."""
    parts: list[str] = []
    start = 0
    escaped = False
    for i, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ",":
            parts.append(value[start:i])
            start = i + 1
            if len(parts) == 2:
                break
    parts.append(value[start:])
    return tuple(parts)


def _split_tabs(field: str) -> list[str]:
    """Split a shortcut list on KConfig `\\t` escapes, skipping `\\\\t`."""
    parts: list[str] = []
    start = 0
    i = 0
    while i < len(field):
        if field[i] == "\\" and i + 1 < len(field):
            if field[i + 1] == "t":
                parts.append(field[start:i])
                start = i + 2
            i += 2
        else:
            i += 1
    parts.append(field[start:])
    return parts


def _sort_tabs(field: str) -> str:
    return r"\t".join(sorted(_split_tabs(field)))


def normalize_shortcut(value: str) -> str:
    """Canonical form of a `kglobalshortcutsrc` value with `\\t`-lists sorted."""
    parts = _split_shortcut(value)
    if len(parts) == 3:
        current, default, label = parts
        return f"{_sort_tabs(current)},{_sort_tabs(default)},{label}"
    if len(parts) == 1:
        return _sort_tabs(parts[0])
    return value


def merge(
    shown: str,
    target: str,
    ours: list[Entry],
    *,
    same: Callable[[str, str], bool] | None = None,
) -> str:
    """`target` with `ours` set in it.

    Existing groups and keys keep their place, new keys go at the end of their
    group and new groups at the end of the file.
    """
    lines = rust_lines(target)
    changed = False
    for entry in ours:
        key, after = _locate(shown, lines, entry)
        if key is not None:
            line = lines[key]
            parsed = _key_line(line)
            eq = parsed.eq if parsed else 0
            old = line[eq + 1 :]
            now = old.lstrip()
            if now != entry.value and not (same is not None and same(now, entry.value)):
                gap = old[: len(old) - len(now)]
                lines[key] = f"{line[: eq + 1]}{gap}{entry.value}"
                changed = True
        elif after is not None:
            lines.insert(after + 1, f"{entry.key}={entry.value}")
            changed = True
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(_group_name(entry.group))
            lines.append(f"{entry.key}={entry.value}")
            changed = True
    if not changed:
        return target
    return "\n".join(lines) + "\n"
