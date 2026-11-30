"""Apply the linker plans for `othala link` and `othala unlink`."""

from collections.abc import Sequence
from datetime import datetime
from os.path import join

from . import cmd_module, link, modules, render, txn
from ._fsread import show
from .cmd_txn import Options, recover
from .paths import Paths


def run(
    paths: Paths,
    names: Sequence[str],
    command: str,
    options: Options,
    *,
    unlink: bool,
    all_enabled: bool,
) -> None:
    if unlink and not (names or all_enabled):
        raise link.LinkError(
            "unlink needs module names, or --all to remove every link",
            "run othala unlink <module>… or othala unlink --all",
        )
    if not unlink and not options.dry_run:
        recover(paths, options)
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    selected = names or cmd_module.enabled(paths, all_modules, machine)
    stow = link.StowDir.modules(paths, all_modules, selected, machine)
    packages = stow.packages()

    if unlink:
        if not options.dry_run:
            recover(paths, options)
        scope, verb = "unlink", "unlinked"
        ops = link.unlink(paths, stow, packages).ops()
    else:
        scope, verb = "link", "linked"
        plan = link.link(
            paths, stow, packages, datetime.now().strftime("%Y%m%d-%H%M%S")
        )
        for change in plan.changes:
            if change.kind == "conflict" and change.backup is not None:
                target = show(join(paths.home, change.link), paths.home)
                backup = show(join(paths.state, change.backup), paths.home)
                action = "would back it up" if options.dry_run else "backing it up"
                options.log(
                    "warn",
                    f"conflict: {target} exists and is not ours, {action} to {backup}",
                    scope="link",
                )
        ops = plan.ops()
        for emitter in render.emitters(paths, selected):
            for write in render.fallbacks(paths, emitter).files:
                ops.append(
                    {
                        "op": "write_file",
                        "loc": write.loc.wire(),
                        "content": write.content,
                        "mode": write.mode,
                    }
                )

    summary = txn.run(paths, scope, command, ops, dry_run=options.dry_run)
    for what in summary.plan:
        options.log("plan", what, scope=scope)
    if not options.dry_run:
        options.log("info", f"{verb}: {' '.join(packages)}", scope="link")
