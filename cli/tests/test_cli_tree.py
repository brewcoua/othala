"""The Python command tree is the one recorded from the Rust CLI: every path, flag, value and positional.

The recorded side is fixtures/command_tree.txt, taken from the Rust binary's `-h`
output; the Python side comes from the parser itself. `help` subcommands are
Python's own spelling of `--help` and are left out of both. What clap hid (`mod`,
`wallpaper remove`, `sync pkgs`) is checked by parsing it.
"""

import argparse
import ast
import contextlib
import io
import unittest
from pathlib import Path

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)

from othala import cli

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GLOBALS = {
    "--dry-run": ("flag", ()),
    "--verbose": ("flag", ()),
    "--quiet": ("flag", ()),
    "--color": ("value", ("auto", "always", "never")),
    "--yes": ("flag", ()),
    "--no-input": ("flag", ()),
}
BUILTIN = {"--help", "--version"}

type Node = dict[str, object]
type Tree = dict[tuple[str, ...], Node]


def recorded_tree() -> Tree:
    """The command tree of the Rust CLI this one replaced, read from its `-h` output."""
    return ast.literal_eval((FIXTURES / "command_tree.txt").read_text())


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


class CommandTree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recorded = recorded_tree()
        cls.python = python_tree()

    def test_every_recorded_command_path_exists_in_python(self):
        self.assertEqual(
            sorted(_name(p) for p in self.recorded if p not in self.python), []
        )

    def test_python_has_no_command_the_recording_lacks(self):
        self.assertEqual(
            sorted(_name(p) for p in self.python if p not in self.recorded), []
        )

    def test_global_options_exist_on_every_command(self):
        for tree in (self.recorded, self.python):
            for path, node in tree.items():
                options = node["options"]
                assert isinstance(options, dict)
                for name, spec in GLOBALS.items():
                    self.assertEqual(options.get(name), spec, _name(path))

    def test_options_match(self):
        for path, node in self.recorded.items():
            if path in self.python:
                self.assertEqual(
                    self.python[path]["options"], node["options"], _name(path)
                )

    def test_positionals_match(self):
        for path, node in self.recorded.items():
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
