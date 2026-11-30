"""`othala sync`: packages and plugins."""

from collections.abc import Sequence

from . import cmd_setup, cmd_update
from ._theme_files import UsageError
from .cmd_txn import Options, mutating
from .paths import Paths


def run(
    paths: Paths,
    target: str,
    names: Sequence[str],
    command: str,
    options: Options,
) -> None:
    if names and target != "pkg":
        raise UsageError("usage: othala sync pkg [<module>…]; only pkg takes modules")
    with mutating(paths, options):
        if target != "plugins":
            cmd_update.packages(paths, command, options, names, "sync")
        if target != "pkg":
            cmd_setup.plugins(paths, command, options)
