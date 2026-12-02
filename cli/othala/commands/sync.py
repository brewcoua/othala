"""`othala sync`: packages and plugins."""

from collections.abc import Sequence

from ..context import Options, mutating
from ..errors import UsageError
from ..paths import Paths
from ..workflow import setup as cmd_setup
from ..workflow import update as cmd_update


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
