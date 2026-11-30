"""Apply the linker plans for `othala link` and `othala unlink`."""

from collections.abc import Sequence

from . import cmd_module, emit_ops, link, merge, modules, txn
from .cmd_txn import Options, mutating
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
    with mutating(paths, options):
        all_modules = modules.load_all(paths)
        machine = modules.distro()
        selected = names or cmd_module.enabled(paths, all_modules, machine)
        stow = link.StowDir.modules(paths, all_modules, selected, machine)
        packages = stow.packages()
        if unlink:
            scope, verb = "unlink", "unlinked"
            ops = link.unlink(paths, stow, packages).ops()
        else:
            scope, verb = "link", "linked"
            plan = link.link(paths, stow, packages, link.stamp())
            for message in plan.conflicts(paths, dry_run=options.dry_run):
                options.log("warn", message, scope="link")
            ops = plan.ops()
            ops.extend(emit_ops.fallback_ops(paths, selected))
            ops.extend(
                merge.plan(
                    paths,
                    selected,
                    merge.asker(paths, options, scope),
                    all_modules,
                ).ops()
            )
        summary = txn.run(
            paths,
            scope,
            command,
            ops,
            dry_run=options.dry_run,
            locked=not options.dry_run,
        )
    for what in summary.plan:
        options.log("plan", what, scope=scope)
    if not options.dry_run:
        options.log("info", f"{verb}: {' '.join(packages)}", scope="link")
