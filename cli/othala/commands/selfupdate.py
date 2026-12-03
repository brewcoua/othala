"""Report releases or update the managed checkout from the CLI."""

import json
import sys

from ..context import Options, recover
from ..paths import Paths
from ..selfupdate.updater import Updater, tag_version
from ..ui.caps import Caps
from ..ui.style import GREEN, YELLOW, paint


def check(paths: Paths, pin: str | None, *, as_json: bool, caps: Caps) -> str:
    available = Updater(paths).check(pin)
    if as_json:
        return json.dumps(available.to_json(), indent=2) + "\n"
    if available.newer:
        return (
            f"othala {paint(caps, YELLOW, available.latest)} is available "
            f"(this is {available.current}); run othala self update\n"
        )
    return f"othala {paint(caps, GREEN, available.current)} is the latest\n"


def update(paths: Paths, pin: str | None, options: Options) -> None:
    updater = Updater(paths)
    if pin is not None:
        pin = tag_version(pin)
    if not options.dry_run:
        recover(paths, options)
    outcome = updater.update(pin=pin, dry_run=options.dry_run)
    source = outcome.from_commit[:12]
    target = outcome.to_commit[:12]
    match outcome.kind:
        case "up-to-date":
            message = "the managed checkout is up to date"
        case "ahead":
            message = "the managed checkout is ahead of its upstream"
        case "available":
            message = f"would update the managed checkout from {source} to {target}"
        case _:
            message = f"updated the managed checkout from {source} to {target}"
    options.log("info", message, scope="self")
    if outcome.venv_swapped:
        sys.stdout.flush()
        sys.stderr.flush()
        updater.reexec()
