"""Change the primary KScreen output and follow it with a split theme."""

from . import _proc, cmd_theme, resolve, screens
from ._txn_op import TxnError
from .cmd_txn import Options
from .paths import Paths


def primary(paths: Paths, output: str, command: str, options: Options) -> int:
    names = [monitor.name for monitor in screens.all_monitors()]
    if output not in names:
        raise TxnError(f"no output named {output}; there are {', '.join(names)}")
    if not options.dry_run:
        try:
            _proc.check(["kscreen-doctor", f"output.{output}.priority.1"])
        except _proc.ProcError as error:
            raise TxnError(error.chain()) from error
    state = resolve.read_state(paths)
    if state is not None and state["wallpaper"]["mode"] != "duplicate":
        cmd_theme.reapply(paths, command, options)
    return 0
