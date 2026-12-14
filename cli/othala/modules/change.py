"""Enable and disable modules: one transaction per module, with its links, merges and service."""

from collections.abc import Sequence
from functools import partial

from ..context import Options
from ..link import merge
from ..link import plan as link
from ..link.plan import StowDir
from ..paths import Paths
from ..sysio import proc as _proc
from ..txn import engine as txn
from . import catalog as modules
from . import local_toml, recipe, selection
from .catalog import Distro, Module


def _newly_enabled(
    all_modules: Sequence[Module],
    names: Sequence[str],
    on: list[str],
    machine: Distro | None,
    options: Options,
) -> list[str]:
    todo = []
    for name in modules.closure(all_modules, names):
        if name in on:
            options.log("info", f"{name} is already enabled", scope="module")
        else:
            todo.append(name)
    selection.validate_available(all_modules, todo, machine)
    return todo


def _newly_disabled(
    all_modules: Sequence[Module],
    names: Sequence[str],
    on: list[str],
    options: Options,
) -> list[str]:
    for name in names:
        modules.find(all_modules, name)
    for name in names:
        if name not in on:
            options.log("info", f"{name} is not enabled", scope="module")
    going = set(names)
    # `on` is prerequisites-first, so each dependent sees the full cascade.
    for name in on:
        if name in going:
            continue
        for required in modules.find(all_modules, name).requires:
            if required in going:
                going.add(name)
                options.log(
                    "info",
                    f"also disabling {name}, which requires {required}",
                    scope="module",
                )
                break
    return [name for name in reversed(on) if name in going]


def systemctl(options: Options, calls: Sequence[Sequence[str]]) -> None:
    """`systemctl --user` with each argument list in turn, or what would run under `--dry-run`."""
    for args in calls:
        argv = ["systemctl", "--user", *args]
        if options.dry_run:
            options.log("info", f"would run {_proc.display(argv)}", scope="module")
        else:
            _proc.check(argv)


def _run_txn(
    paths: Paths, command: str, ops: list[dict[str, object]], options: Options
) -> None:
    txn.run(
        paths,
        "module",
        command,
        ops,
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )


def _enable(
    paths: Paths,
    all_modules: Sequence[Module],
    module: Module,
    on: list[str],
    command: str,
    options: Options,
) -> None:
    """One module, in one transaction: the list in local.toml, its links and merges."""
    on.append(module.name)
    merged = merge.plan(
        paths,
        [module.name],
        merge.asker(paths, options, "module"),
        all_modules,
    )
    # A key kept for good was added to local.toml: build on that text, and write it once.
    local, exists = local_toml.read(paths)
    if merged.local is not None:
        local, exists = local_toml.parse(merged.local), True
        merged.local = None
    local_toml.put(local, ["modules", "enabled"], on)
    ops: list[dict[str, object]] = [
        {
            "op": "write_file",
            "loc": {"root": "config", "rel": "local.toml"},
            "content": local_toml.render(local, exists).encode(),
            "mode": 0o644,
        }
    ]

    machine = modules.distro()
    assert machine is not None  # `runs_here` refused a machine with no distribution
    ops.extend(
        recipe.install_ops(
            paths,
            all_modules,
            [module.name],
            machine,
            partial(options.log, scope="module"),
            yes=options.yes,
        )
    )

    stow = StowDir.modules(
        paths,
        all_modules,
        [module.name],
        machine,
        active=set(on),
        peer_overlays_for=module.name,
    )
    plan = link.link(paths, stow, stow.packages(), link.stamp())
    for message in plan.conflicts(paths, dry_run=options.dry_run):
        options.log("warn", message, scope="module")
    ops.extend(plan.ops())
    ops.extend(merged.ops())

    _run_txn(paths, command, ops, options)
    if not options.dry_run:
        options.log("info", f"enabled {module.name}", scope="module")


def add(
    paths: Paths,
    names: Sequence[str],
    command: str,
    options: Options,
    *,
    initial: list[str] | None = None,
) -> None:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    on = selection.enabled(paths, all_modules, machine) if initial is None else initial
    todo = _newly_enabled(all_modules, names, on, machine, options)
    for name in todo:
        module = modules.find(all_modules, name)
        _enable(paths, all_modules, module, on, command, options)
        # Linked and installed either way: a service that will not start is a warning, not a rollback.
        if module.service is not None:
            try:
                systemctl(
                    options, [["daemon-reload"], ["enable", "--now", module.service]]
                )
            except _proc.ProcError as error:
                options.log(
                    "warn",
                    f"{module.service} did not start: {error.chain()}; othala module start {name} retries",
                    scope="module",
                )


def rm(paths: Paths, names: Sequence[str], command: str, options: Options) -> None:
    all_modules = modules.load_all(paths)
    document, _ = local_toml.read(paths)
    on = modules.enabled(all_modules, modules.distro(), selection.listed(document))
    for name in _newly_disabled(all_modules, names, on, options):
        module = modules.find(all_modules, name)
        # Before its unit files go: a running unit would outlive them.
        if module.service is not None:
            try:
                systemctl(options, [["disable", "--now", module.service]])
            except _proc.ProcError as error:
                options.log(
                    "warn",
                    f"{module.service} was not stopped: {error.chain()}",
                    scope="module",
                )
        on = [n for n in on if n != name]
        stow = StowDir.modules(
            paths,
            all_modules,
            [name],
            modules.distro(),
            active=set(on),
            all_overlays=True,
            peer_overlays_for=name,
        )
        ops: list[dict[str, object]] = [
            selection.enabled_op(paths, on),
            *link.unlink(paths, stow, stow.packages()).ops(),
        ]
        _run_txn(paths, command, ops, options)
        if not options.dry_run:
            options.log(
                "info", f"disabled {name}; its packages stay installed", scope="module"
            )
