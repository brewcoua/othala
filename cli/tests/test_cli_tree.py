"""The Python command tree is the one recorded from the Rust CLI: every path, flag, value and positional.

The recorded side is fixtures/command_tree.txt, taken from the Rust binary's `-h`
output; the Python side comes from the Click tree itself. `help` subcommands are
Python's own spelling of `--help` and are left out of both. What clap hid (`mod`,
`wallpaper remove`, `sync pkgs`) is checked by parsing it.
"""

import ast
import unittest
from pathlib import Path

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)
import click

from othala.cli import main as cli
from othala.cli.base import Choice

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


def _python_node(command: click.Command) -> tuple[Node, dict[str, click.Command]]:
    options: dict[str, tuple[str, tuple[str, ...]]] = {}
    args = []
    for param in command.params:
        choices = tuple(param.type.choices) if isinstance(param.type, Choice) else ()
        if isinstance(param, click.Option):
            long = next((o for o in param.opts if o.startswith("--")), param.opts[0])
            if long not in BUILTIN:
                flag = param.is_flag or param.count
                options[long] = ("flag" if flag else "value", choices)
        elif param.nargs == -1:
            args.append(("+" if param.required else "*", choices))
        else:
            args.append(("1" if param.required else "?", choices))
    children: dict[str, click.Command] = {}
    if isinstance(command, click.Group):
        for name, child in command.commands.items():
            if name != "help" and child not in children.values():
                children[name] = child
    return {"options": options, "args": args}, children


def python_tree() -> Tree:
    tree: Tree = {}
    pending: list[tuple[tuple[str, ...], click.Command]] = [((), cli.APP)]
    while pending:
        path, command = pending.pop(0)
        node, children = _python_node(command)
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

    def test_hidden_aliases_parse(self):
        for argv, path in (
            (["mod"], "othala module list"),
            (["wallpaper", "remove", "x"], "othala wallpaper rm"),
            (["sync", "packages"], "othala sync"),
            (["sync", "pkgs"], "othala sync"),
        ):
            _, ctx = cli._parse(argv)
            self.assertEqual(ctx.command_path, path, argv)


if __name__ == "__main__":
    unittest.main()
