"""Merged files: `modules/<layer>/<name>/merge/<path>` sets top-level keys (JSON,
TOML) or keys in their groups (KConfig, any other name) of `~/<path>`.

A program rewrites that file as it runs, so it cannot be a link into the
checkout. `plan` reads the targets and returns the writes; it changes nothing.
"""

import copy
import json
import os
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePath
from typing import Any, Literal

import tomlkit
from tomlkit.exceptions import ParseError

from ..context import Options, interactive
from ..kde import kconfig
from ..modules import catalog as modules
from ..modules import local_toml
from ..paths import PathError, Paths, display_path
from ..sysio import fsread as _fsread
from ..sysio import jsondoc as theme
from ..sysio import rooted as files
from ..txn.engine import TxnError
from ..txn.fs import Loc, TxnFs
from ..ui import prompt as _prompt

Choice = Literal["keep", "always", "take"]
Format = Literal["json", "toml", "kconfig"]

# What othala last wrote for each merged key, by target path under $HOME.
Record = dict[str, dict[str, str]]


def compact(value: Any, *, sort_keys: bool = False) -> str:
    """`serde_json::Value::to_string`; the record compares against Rust's strings."""
    if isinstance(value, dict):
        keys = sorted(value) if sort_keys else value
        entries = (
            f"{compact(key)}:{compact(value[key], sort_keys=sort_keys)}" for key in keys
        )
        return "{" + ",".join(entries) + "}"
    if isinstance(value, list):
        return "[" + ",".join(compact(v, sort_keys=sort_keys) for v in value) + "]"
    if isinstance(value, float):
        text = repr(value)
        mantissa, sep, exponent = text.partition("e")
        if sep:
            power = int(exponent)
            return (
                format(Decimal(text), "f") if power == -5 else f"{mantissa}e{power:+d}"
            )
        return text
    return json.dumps(value, ensure_ascii=False, default=str)


def pretty(value: Any, depth: int = 0) -> str:
    """`serde_json::to_string_pretty`: two spaces, `{}` and `[]` when empty."""
    if isinstance(value, (dict, list)) and value:
        inner, outer = "  " * (depth + 1), "  " * depth
        if isinstance(value, dict):
            rows = [
                f"{inner}{json.dumps(k, ensure_ascii=False)}: {pretty(v, depth + 1)}"
                for k, v in value.items()
            ]
            return "{\n" + ",\n".join(rows) + f"\n{outer}}}"
        rows = [f"{inner}{pretty(v, depth + 1)}" for v in value]
        return "[\n" + ",\n".join(rows) + f"\n{outer}]"
    return compact(value)


@dataclass
class Edit:
    """A key changed by hand since othala last wrote it."""

    target: Loc
    key: str
    # The value in the file, None when the key was removed.
    yours: str | None
    ours: str


@dataclass
class Plan:
    """The writes `link` makes for merged files."""

    # Each target that changes: where, the text, its mode.
    files: list[tuple[Loc, str, int]] = field(default_factory=list)
    # The keys asked about, whatever the answer.
    edits: list[Edit] = field(default_factory=list)
    record: str | None = None
    # Copies of the merged KConfig targets, which `othala kde capture` compares the live file with.
    snapshots: list[tuple[Loc, str]] = field(default_factory=list)
    # local.toml with the keys kept for good added.
    local: str | None = None

    def ops(self) -> list[dict[str, object]]:
        writes = [(loc, text, mode) for loc, text, mode in self.files]
        if self.record is not None:
            writes.append((Loc("state", "merged.json"), self.record, 0o644))
        writes.extend((loc, text, 0o644) for loc, text in self.snapshots)
        if self.local is not None:
            writes.append((Loc("config", "local.toml"), self.local, 0o644))
        return [
            {
                "op": "write_file",
                "loc": loc.wire(),
                "content": text.encode(),
                "mode": mode,
            }
            for loc, text, mode in writes
        ]


@dataclass
class _Target:
    loc: Loc
    now: str | dict
    merged: str | dict
    mode: int
    # The TOML target as parsed, which keeps its comments and layout.
    doc: Any = None


_MISSING = object()


def leaves(ours: dict, path: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], Any]]:
    """Each value the fragment sets, by its path: objects and tables are walked
    into, anything else (an array included) is one value, set whole."""
    out: list[tuple[tuple[str, ...], Any]] = []
    for key, value in ours.items():
        if isinstance(value, dict) and value:
            out.extend(leaves(value, (*path, key)))
        else:
            out.append(((*path, key), value))
    return out


def key_id(path: tuple[str, ...]) -> str:
    """How merged.json, `[merge.keep]` and the prompts name a key: `a.b.c`, or
    the path as a JSON array when a part holds a dot."""
    if any("." in part for part in path):
        return compact(list(path))
    return ".".join(path)


def _at(tree: Any, path: tuple[str, ...]) -> Any:
    for part in path:
        if not isinstance(tree, dict) or part not in tree:
            return _MISSING
        tree = tree[part]
    return tree


def _put(
    tree: Any, path: tuple[str, ...], value: Any, table: Callable[[], Any]
) -> None:
    """Set `value` at `path`, making (or replacing with) a `table()` on the way."""
    for part in path[:-1]:
        if not isinstance(tree.get(part), dict):
            tree[part] = table()
        tree = tree[part]
    tree[path[-1]] = value


def read_record(paths: Paths) -> Record:
    text = files.read(paths.state, "merged.json")
    if text is None:
        return {}
    record = theme._parse_json(
        text, f"{files.shown(paths.state, 'merged.json')} is not valid JSON"
    )
    if not isinstance(record, dict) or any(
        not isinstance(keys, dict) or any(not isinstance(v, str) for v in keys.values())
        for keys in record.values()
    ):
        raise PathError("merged.json must map target paths to string-valued keys")
    return record


def kept(document: Any, target: str) -> set[str]:
    """The keys of `target` in local.toml's `[merge.keep]`."""
    merge = document.unwrap().get("merge")
    keep = merge.get("keep") if isinstance(merge, dict) else None
    keys = keep.get(target) if isinstance(keep, dict) else None
    if not isinstance(keys, list):
        return set()
    return {k for k in keys if isinstance(k, str)}


def _object(shown: str, text: str) -> dict:
    value = theme._parse_json(text, f"{shown} is not JSON")
    if not isinstance(value, dict):
        raise PathError(
            f"{shown} is not a JSON object",
            "othala merges top-level keys only; fix or remove the file",
        )
    return value


def _format(rel: str) -> Format:
    suffix = PurePath(rel).suffix
    return "json" if suffix == ".json" else "toml" if suffix == ".toml" else "kconfig"


def _toml(shown: str, text: str) -> Any:
    try:
        return tomlkit.parse(text)
    except ParseError as error:
        raise PathError(f"{shown} is not TOML: {error}") from error


def _read_target(fs: TxnFs, loc: Loc, fmt: Format) -> tuple[Any, int]:
    """The target as it is now: empty when missing, a refusal for a link."""
    meta = fs.lstat(loc)
    if meta is None:
        empty = {"json": {}, "toml": tomlkit.document(), "kconfig": ""}
        return empty[fmt], 0o644
    shown = fs.show(loc)
    if stat.S_ISLNK(meta.st_mode):
        raise PathError(
            f"{shown} is a link, and the program that owns it would write through it into the checkout",
            "move the link aside (rm it, or copy its content over it) and run othala link again",
        )
    if not stat.S_ISREG(meta.st_mode):
        raise PathError(f"{shown} is not a file")
    try:
        text = fs.read_file(loc).decode()
    except UnicodeDecodeError as error:
        raise PathError(
            f"reading {shown}: stream did not contain valid UTF-8"
        ) from error
    parsed = {"json": _object, "toml": _toml}.get(fmt)
    return (parsed(shown, text) if parsed else text), stat.S_IMODE(meta.st_mode)


def _current(lines: list[str], entry: kconfig.Entry) -> str | None:
    try:
        key, _ = kconfig._locate("", lines, entry)
    except kconfig.KconfigError:
        return None
    if key is not None and (parsed := kconfig._key_line(lines[key])) is not None:
        return lines[key][parsed.eq + 1 :].lstrip()
    return None


def targets(paths: Paths, module: modules.Module) -> list[str]:
    """What `module` merges into, relative to `$HOME`."""
    top = os.path.join(module.dir, "merge")
    out = []
    for rel, kind in _fsread.walk(top):
        if kind == "file":
            out.append(rel)
        elif kind != "dir":
            raise PathError(
                f"{_fsread.show(os.path.join(top, rel), paths.home)} is not a file; merge/ holds files"
            )
    return out


def plan(
    paths: Paths,
    names: Sequence[str],
    ask: Callable[[Edit], Choice],
    all_modules: Sequence[modules.Module] | None = None,
) -> Plan:
    """The writes that bring each target of `names` up to the modules' keys.

    Two modules naming the same target merge in order. A key changed by hand
    since othala last wrote it goes to `ask`; a key in `[merge.keep]` is left alone.
    """
    fs = TxnFs(paths)
    if all_modules is None:
        all_modules = modules.load_all(paths)
    old = read_record(paths)
    record: Record = {rel: dict(keys) for rel, keys in old.items()}
    try:
        document, exists = local_toml.read(paths)
    except modules.ModuleError as error:
        raise PathError(str(error), error.hint) from error
    keep_added = False
    edits: list[Edit] = []
    found: dict[str, _Target] = {}

    for name in names:
        module = modules.find(all_modules, name)
        top = os.path.join(module.dir, "merge")
        for rel in targets(paths, module):
            fragment = os.path.join(top, rel)
            source = display_path(_fsread.show(fragment, paths.home))
            content = (
                files.read(
                    paths.root, os.path.relpath(fragment, paths.root), required=True
                )
                or ""
            )
            fmt = _format(rel)
            ours = (
                _object(source, content)
                if fmt == "json"
                else _toml(source, content).unwrap()
                if fmt == "toml"
                else kconfig.parse(source, content)
            )
            if rel not in found:
                loc = Loc("home", rel)
                now, mode = _read_target(fs, loc, fmt)
                doc = None
                if fmt == "toml":
                    doc, now = now, now.unwrap()
                found[rel] = _Target(
                    loc,
                    now,
                    copy.deepcopy(now) if isinstance(now, dict) else now,
                    mode,
                    doc,
                )
            target = found[rel]
            shown = fs.show(target.loc)
            written = record.setdefault(rel, {})
            normalize = kconfig.normalize_shortcut if rel == kconfig.SHORTCUTS else None

            def same(
                yours: str | None,
                other: str,
                *,
                normalize: Callable[[str], str] | None = normalize,
            ) -> bool:
                if yours is None:
                    return False
                if normalize is not None:
                    return normalize(yours) == normalize(other)
                return yours == other

            def decide(
                key: str,
                ours: str,
                yours: str | None,
                *,
                rel: str = rel,
                target: _Target = target,
                written: dict[str, str] = written,
                same: Callable[[str | None, str], bool] = same,
            ) -> bool:
                nonlocal keep_added
                if key in kept(document, rel):
                    return False
                if same(yours, ours) or key not in written or same(yours, written[key]):
                    written[key] = ours
                    return True
                edit = Edit(target.loc, key, yours, ours)
                choice = ask(edit)
                edits.append(edit)
                if choice == "take":
                    written[key] = ours
                    return True
                if choice == "always":
                    written.pop(key, None)
                    local_toml.put(
                        document,
                        ["merge", "keep", rel],
                        sorted({*kept(document, rel), key}),
                    )
                    keep_added = True
                return False

            if (
                isinstance(ours, dict)
                and isinstance(target.now, dict)
                and isinstance(target.merged, dict)
            ):
                for path, value in leaves(ours):
                    found_now = _at(target.now, path)
                    yours = None if found_now is _MISSING else compact(found_now)
                    if decide(key_id(path), compact(value), yours):
                        _put(target.merged, path, value, dict)
                        if target.doc is not None:
                            _put(target.doc, path, value, tomlkit.table)
            elif (
                isinstance(ours, list)
                and isinstance(target.now, str)
                and isinstance(target.merged, str)
            ):
                lines = kconfig.rust_lines(target.now)
                take = [
                    entry
                    for entry in ours
                    if decide(entry.id, entry.value, _current(lines, entry))
                ]
                target.merged = kconfig.merge(
                    shown, target.merged, take, same=same if normalize else None
                )

    result = Plan(edits=edits)
    record = {rel: keys for rel, keys in record.items() if keys}
    for rel, target in found.items():
        if isinstance(target.merged, str):
            at = Loc("state", f"merged/{rel}")
            if files.read(paths.state, at.rel) != target.merged:
                result.snapshots.append((at, target.merged))
    for target in found.values():
        if compact(target.now, sort_keys=True) == compact(
            target.merged, sort_keys=True
        ):
            continue
        if target.doc is not None:
            text = tomlkit.dumps(target.doc)
        elif isinstance(target.merged, dict):
            text = pretty(target.merged) + "\n"
        else:
            text = target.merged
        result.files.append((target.loc, text, target.mode))
    if record != old:
        # The record is a BTreeMap of BTreeMaps in Rust: sorted at both levels.
        ordered = {
            rel: dict(sorted(keys.items())) for rel, keys in sorted(record.items())
        }
        result.record = pretty(ordered) + "\n"
    if keep_added:
        result.local = local_toml.render(document, exists)
    return result


def asker(paths: Paths, options: Options, scope: str) -> Callable[[Edit], Choice]:
    """Asks about each edit in a terminal. Anywhere else, or with `--yes`, the hand
    edit is kept: that loses nothing, and taking ours is the choice that would."""
    fs = TxnFs(paths)

    def ask(edit: Edit) -> Choice:
        at = f"{fs.show(edit.target)} {edit.key}"
        yours = "(removed)" if edit.yours is None else edit.yours
        if not interactive(options):
            options.log(
                "warn",
                f"{at} was changed by hand ({yours}), so it is kept; othala link asks about it in a terminal",
                scope=scope,
            )
            return "keep"
        if options.yes:
            return "keep"
        choices: list[tuple[str, Choice]] = [
            (f"keep yours: {yours}", "keep"),
            ("keep yours always", "always"),
            (f"take ours: {edit.ours}", "take"),
        ]
        return _select(f"{at} was changed by hand", choices)

    return ask


def _select(question: str, choices: list[tuple[str, Choice]]) -> Choice:
    try:
        return choices[_prompt.select(question, [label for label, _ in choices])][1]
    except _prompt.PromptError as error:
        raise TxnError(str(error)) from None
