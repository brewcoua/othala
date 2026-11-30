"""The Python command tree covers the Rust one: every path, flag, value and positional.

The Rust side is read from the built binary's `-h` output (set OTHALA_RUST_BIN),
the Python side from the parser itself. `help` subcommands are Python's own
spelling of `--help` and are left out of both. What clap hides (`mod`,
`wallpaper remove`, `sync pkgs`) is checked by parsing it.
"""

import argparse
import contextlib
import io
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)

from othala import cli

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")
FIXTURE = Path(__file__).resolve().parent / "fixtures/config"
GLOBALS = {
    "--dry-run": ("flag", ()),
    "--verbose": ("flag", ()),
    "--quiet": ("flag", ()),
    "--color": ("value", ("auto", "always", "never")),
    "--yes": ("flag", ()),
    "--no-input": ("flag", ()),
}
BUILTIN = {"--help", "--version"}
ARITY = {("<", False): "1", ("[", False): "?", ("<", True): "+", ("[", True): "*"}

type Node = dict[str, object]
type Tree = dict[tuple[str, ...], Node]


def _choices(text: str) -> tuple[str, ...]:
    found = re.search(r"\[possible values: ([^\]]+)\]", text)
    return tuple(found.group(1).split(", ")) if found else ()


def _rust_help(path: tuple[str, ...]) -> str:
    assert RUST_BIN
    with tempfile.TemporaryDirectory() as home:
        env = {
            "HOME": home,
            "XDG_CONFIG_HOME": f"{home}/.config",
            "XDG_STATE_HOME": f"{home}/.local/state",
            "XDG_DATA_HOME": f"{home}/.local/share",
            "XDG_CACHE_HOME": f"{home}/.cache",
            "OTHALA_ROOT": str(FIXTURE),
            "NO_COLOR": "1",
            "COLUMNS": "400",
        }
        done = subprocess.run(
            [RUST_BIN, *path, "-h"], env=env, capture_output=True, text=True, check=True
        )
    return done.stdout


def _entries(section: str) -> list[str]:
    """The entries of a help section: an indented line, then its continuations."""
    entries: list[str] = []
    for line in section.splitlines():
        if re.match(r"^  \S|^      --", line) or not entries:
            entries.append(line)
        else:
            entries[-1] += " " + line.strip()
    return entries


def _rust_node(path: tuple[str, ...]) -> tuple[Node, list[str]]:
    sections: dict[str, str] = {}
    current = ""
    usage = ""
    for line in _rust_help(path).splitlines():
        if line.startswith("Usage:"):
            usage = line
        elif re.match(r"^\w+:$", line):
            current = line[:-1]
            sections[current] = ""
        elif current:
            sections[current] += line + "\n"
    children = [
        entry.split()[0]
        for entry in _entries(sections.get("Commands", ""))
        if entry.split()[0] != "help"
    ]
    options: dict[str, tuple[str, tuple[str, ...]]] = {}
    for entry in _entries(sections.get("Options", "")):
        found = re.match(r"^\s*(?:-\w, )?(--[\w-]+)( <[^>]+>)?", entry)
        if found and found[1] not in BUILTIN:
            options[found[1]] = ("value" if found[2] else "flag", _choices(entry))
    values = {
        found[1]: _choices(entry)
        for entry in _entries(sections.get("Arguments", ""))
        if (found := re.match(r"^\s+[<\[]([^>\]]+)[>\]]", entry))
    }
    tail = usage.split("[OPTIONS]", 1)[1] if "[OPTIONS]" in usage else ""
    # `<ROLE VALUE> <ROLE VALUE>...` is one open-ended pair list needing two.
    tail = re.sub(r"(<[^>]+>) \1\.\.\.", r"\1...", tail)
    args = []
    for found in re.finditer(r"([<\[])([^>\]]+)[>\]](\.\.\.)?", tail):
        if found[2] == "COMMAND" and children:
            continue
        args.append((ARITY[found[1], bool(found[3])], values.get(found[2], ())))
    return {"options": options, "args": args}, children


def rust_tree() -> Tree:
    tree: Tree = {}
    pending: list[tuple[str, ...]] = [()]
    while pending:
        path = pending.pop(0)
        node, children = _rust_node(path)
        tree[path] = node
        pending.extend((*path, child) for child in children)
    return tree


def _python_node(
    parser: argparse.ArgumentParser,
) -> tuple[Node, dict[str, argparse.ArgumentParser]]:
    options: dict[str, tuple[str, tuple[str, ...]]] = {}
    args = []
    children: dict[str, argparse.ArgumentParser] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            seen: set[int] = set()
            for name, child in action.choices.items():
                if name != "help" and id(child) not in seen:
                    seen.add(id(child))
                    children[name] = child
        elif action.option_strings:
            long = next(
                (o for o in action.option_strings if o.startswith("--")),
                action.option_strings[0],
            )
            if long not in BUILTIN:
                kind = "flag" if action.nargs == 0 else "value"
                options[long] = (kind, tuple(map(str, action.choices or ())))
        else:
            arity: dict[int | str | None, str] = {
                None: "1",
                "?": "?",
                "*": "*",
                "+": "+",
                argparse.REMAINDER: "*",
            }
            args.append((arity[action.nargs], tuple(map(str, action.choices or ()))))
    return {"options": options, "args": args}, children


def python_tree() -> Tree:
    tree: Tree = {}
    pending: list[tuple[tuple[str, ...], argparse.ArgumentParser]] = [
        ((), cli._parser())
    ]
    while pending:
        path, parser = pending.pop(0)
        node, children = _python_node(parser)
        tree[path] = node
        pending.extend(((*path, name), child) for name, child in children.items())
    return tree


def _name(path: tuple[str, ...]) -> str:
    return " ".join(path) or "othala"


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class CommandTree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rust = rust_tree()
        cls.python = python_tree()

    def test_every_rust_command_path_exists_in_python(self):
        self.assertEqual(
            sorted(_name(p) for p in self.rust if p not in self.python), []
        )

    def test_python_has_no_command_rust_lacks(self):
        self.assertEqual(
            sorted(_name(p) for p in self.python if p not in self.rust), []
        )

    def test_global_options_exist_on_every_command(self):
        for tree in (self.rust, self.python):
            for path, node in tree.items():
                options = node["options"]
                assert isinstance(options, dict)
                for name, spec in GLOBALS.items():
                    self.assertEqual(options.get(name), spec, _name(path))

    def test_options_match(self):
        for path, node in self.rust.items():
            if path in self.python:
                self.assertEqual(
                    self.python[path]["options"], node["options"], _name(path)
                )

    def test_positionals_match(self):
        for path, node in self.rust.items():
            if path in self.python:
                self.assertEqual(self.python[path]["args"], node["args"], _name(path))

    def test_scheme_set_needs_a_role_and_a_value(self):
        # clap refuses it while parsing, before the scheme is looked up.
        with (
            contextlib.redirect_stderr(io.StringIO()) as err,
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main(["scheme", "set", "x", "y"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("2 values required", err.getvalue())

    def test_hidden_aliases_parse(self):
        parser = cli._parser()
        for argv in (
            ["mod"],
            ["wallpaper", "remove", "x"],
            ["sync", "packages"],
            ["sync", "pkgs"],
        ):
            self.assertTrue(parser.parse_args(argv), argv)


if __name__ == "__main__":
    unittest.main()
