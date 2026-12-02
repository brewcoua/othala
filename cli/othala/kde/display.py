"""Change the primary KScreen output."""

import json

from ..commands.txn import Options
from ..sysio import proc as _proc
from ..txn.op import TxnError


def primary(output: str, options: Options) -> int:
    try:
        listed = json.loads(_proc.check(["kscreen-doctor", "-j"]).stdout)["outputs"]
        names = [o["name"] for o in listed if o["connected"]]
        if output not in names:
            raise TxnError(f"no output named {output}; there are {', '.join(names)}")
        if not options.dry_run:
            _proc.check(["kscreen-doctor", f"output.{output}.priority.1"])
    except _proc.ProcError as error:
        raise TxnError(error.chain()) from error
    except (ValueError, KeyError, TypeError) as error:
        raise TxnError(f"reading kscreen-doctor: {error}") from error
    return 0
