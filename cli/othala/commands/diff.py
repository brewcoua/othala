"""Report pending link and merge changes without applying them."""

import json
from collections.abc import Callable
from datetime import datetime

from ..link import drift
from ..link import plan as link
from ..modules import catalog as modules
from ..modules import selection
from ..paths import Paths
from ..txn.fs import TxnFs

_STYLES = {"+": "\x1b[32m", "!": "\x1b[1m\x1b[31m"}
_WARN_STYLE = "\x1b[1m\x1b[33m"


def run(
    paths: Paths, *, as_json: bool, color: bool, log: Callable[[str, str], None]
) -> str:
    fs = TxnFs(paths)
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    selected = selection.enabled(paths, all_modules, machine)
    chosen_options = selection.module_options(paths, all_modules)
    stow = link.StowDir.modules(
        paths, all_modules, selected, machine, options=chosen_options
    )
    plan = link.link(
        paths, stow, stow.packages(), datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    rows = list(drift.link_rows(fs, plan))
    rows.extend(drift.merge_rows(fs, selected))
    if as_json:
        return (
            json.dumps([row.data for row in rows], ensure_ascii=False, indent=2) + "\n"
        )
    if not rows:
        log("info", "no drift: every link and merged key is in place")
    lines = []
    for row in rows:
        sign = row.sign
        if color:
            sign = f"{_STYLES.get(sign, _WARN_STYLE)}{sign}\x1b[0m"
        lines.append(f"{sign} {row.text}\n")
    return "".join(lines)
