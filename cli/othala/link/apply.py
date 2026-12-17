"""Apply the linker plans for `othala link` and `othala unlink`."""

from collections.abc import Sequence

from ..context import Options, mutating
from ..modules import catalog as modules
from ..modules import selection
from ..paths import Paths
from ..txn import engine as txn
from . import merge
from . import plan as link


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
        enabled = selection.enabled(paths, all_modules, machine)
        chosen_options = selection.module_options(paths, all_modules)
        selected = names or enabled
        if unlink:
            stow = link.StowDir.modules(
                paths,
                all_modules,
                selected,
                machine,
                all_overlays=True,
                all_options=True,
            )
        else:
            stow = link.StowDir.modules(
                paths,
                all_modules,
                selected,
                machine,
                active=set(enabled) | set(selected),
                options=chosen_options,
            )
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
            ops.extend(
                merge.plan(
                    paths,
                    selected,
                    merge.asker(paths, options, scope),
                    all_modules,
                ).ops()
            )
        txn.run(
            paths,
            scope,
            command,
            ops,
            dry_run=options.dry_run,
            locked=not options.dry_run,
            report=True,
        )
    if not options.dry_run:
        options.log("info", f"{verb}: {' '.join(packages)}", scope="link")
