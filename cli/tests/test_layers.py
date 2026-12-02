"""Imports point down: only cli/ and commands/ know the command line exists."""

import ast
import unittest
from pathlib import Path

import othala

PACKAGE = Path(othala.__file__).resolve().parent
# __main__ is the entry point; it has to reach cli.
FRONT = ("othala.cli", "othala.commands", "othala.__main__")
FORBIDDEN = ("othala.cli", "othala.commands", "click")


def _imports(path: Path, module: str) -> list[str]:
    package = module.rpartition(".")[0]
    names = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package.rsplit(".", node.level - 1)[0]
                base = f"{anchor}.{base}".rstrip(".")
            # `from . import cli` imports a module named by the alias.
            names.extend(f"{base}.{alias.name}" for alias in node.names)
    return names


class Layers(unittest.TestCase):
    def test_only_the_front_imports_cli_commands_or_click(self):
        offenders = []
        for path in sorted(PACKAGE.rglob("*.py")):
            module = ".".join(
                ("othala", *path.relative_to(PACKAGE).with_suffix("").parts)
            )
            if module.startswith(FRONT):
                continue
            offenders.extend(
                f"{module} imports {name}"
                for name in _imports(path, module)
                if any(name == f or name.startswith(f"{f}.") for f in FORBIDDEN)
            )
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
