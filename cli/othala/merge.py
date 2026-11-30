"""Merged files: `modules/<layer>/<name>/merge/<path>` sets top-level keys (JSON)
or keys in their groups (KConfig, any name not ending in `.json`) of `~/<path>`.

A program rewrites that file as it runs, so it cannot be a link into the
checkout. `plan` reads the targets and returns the writes; it changes nothing.
"""

import json
import os
import stat
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePath
from typing import Any, Literal

from . import _fsread, kconfig, local_toml, modules, theme
from . import _theme_files as files
from ._txn_fs import Loc, TxnFs
from .cmd_txn import Options, interactive
from .paths import PathError, Paths, display_path
from .txn import TxnError

Choice = Literal["keep", "always", "take"]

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
    return json.dumps(value, ensure_ascii=False)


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


def _read_target(fs: TxnFs, loc: Loc, is_json: bool) -> tuple[str | dict, int]:
    """The target as it is now: empty when missing, a refusal for a link."""
    meta = fs.lstat(loc)
    if meta is None:
        return ({} if is_json else ""), 0o644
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
    return (_object(shown, text) if is_json else text), stat.S_IMODE(meta.st_mode)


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
            is_json = PurePath(rel).suffix == ".json"
            ours = (
                _object(source, content) if is_json else kconfig.parse(source, content)
            )
            if rel not in found:
                loc = Loc("home", rel)
                now, mode = _read_target(fs, loc, is_json)
                found[rel] = _Target(
                    loc, now, dict(now) if isinstance(now, dict) else now, mode
                )
            target = found[rel]
            shown = fs.show(target.loc)
            written = record.setdefault(rel, {})

            def decide(
                key: str,
                ours: str,
                yours: str | None,
                *,
                rel: str = rel,
                target: _Target = target,
                written: dict[str, str] = written,
            ) -> bool:
                nonlocal keep_added
                if key in kept(document, rel):
                    return False
                if yours == ours or key not in written or yours == written[key]:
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
                for key, value in ours.items():
                    yours = compact(target.now[key]) if key in target.now else None
                    if decide(key, compact(value), yours):
                        target.merged[key] = value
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
                target.merged = kconfig.merge(shown, target.merged, take)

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
        text = (
            pretty(target.merged) + "\n"
            if isinstance(target.merged, dict)
            else target.merged
        )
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
    sys.stderr.write(f"? {question}\n")
    for number, (label, _) in enumerate(choices, 1):
        sys.stderr.write(f"  {number}) {label}\n")
    while True:
        sys.stderr.write(f"  choice [1-{len(choices)}, default 1]: ")
        sys.stderr.flush()
        try:
            answer = input().strip()
        except EOFError:
            raise TxnError("operation was canceled by the user") from None
        except KeyboardInterrupt:
            raise TxnError("operation was interrupted by the user") from None
        if not answer:
            return choices[0][1]
        if answer.isdigit() and 1 <= int(answer) <= len(choices):
            return choices[int(answer) - 1][1]
