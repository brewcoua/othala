"""Bring the managed checkout, packages, links and system files up to date."""

from collections.abc import Sequence
from functools import partial
from pathlib import Path

from .. import compat, repo
from ..assets import plasma_themes
from ..context import Options, mutating
from ..doctor import report as doctor
from ..link import apply as link_apply
from ..link import plan as link
from ..machine import hardware, system
from ..modules import catalog as modules
from ..modules import local_toml, recipe, selection
from ..paths import PathError, Paths
from ..sysio import proc as _proc
from ..txn import engine as txn
from ..txn.fs import Loc, TxnFs
from ..ui.log import STEP_LOG
from . import steps as cmd_steps


def run(paths: Paths, command: str, options: Options) -> int:
    with mutating(paths, options), cmd_steps.open_log(paths, "update", options) as log:
        steps = cmd_steps.Steps("update", options, 10, log)
        resume = "run othala update again"
        steps.next("othala")
        options.log("info", "the CLI updates with the managed checkout", scope="update")
        steps.next("repo")
        try:
            repo.pull(paths, command, options)
        except cmd_steps.STEP_ERRORS as error:
            options.log(
                "warn",
                f"could not update the checkout ({error}); updating from it as it is",
                scope="update",
            )
        steps.must(
            "run othala self update, or othala repo pull",
            partial(compat.require, paths),
        )
        steps.must(resume, partial(_migrate_modules, paths, command, options))

        steps.next("system upgrade")
        steps.must(resume, partial(_upgrade, paths, command, options))
        steps.next("declared packages")
        steps.must(
            "run othala sync pkg, then othala update",
            partial(packages, paths, command, options),
        )
        steps.next("recipe updates")
        steps.must(resume, partial(_recipes, paths, command, options))

        steps.next("hardware")
        steps.must(
            "run othala hardware, then othala update",
            partial(_check, hardware.run, paths, command, options),
        )
        steps.next("links")
        steps.must(
            "run othala link, then othala update",
            partial(
                link_apply.run,
                paths,
                (),
                command,
                options,
                unlink=False,
                all_enabled=False,
            ),
        )
        steps.next("themes")
        if "plasma" in selection.enabled(
            paths, modules.load_all(paths), modules.distro()
        ):
            steps.must(
                "run othala setup --only themes",
                partial(plasma_themes.install, paths, command, options),
            )
        else:
            options.log(
                "info",
                "the Plasma module is disabled; skipping Global Themes",
                scope="update",
            )
        steps.next("system files")
        steps.must(
            "run othala system", partial(_check, system.run, paths, command, options)
        )
        steps.next("doctor")
        return doctor.command(
            paths, as_json=False, caps=options.caps, tee=STEP_LOG.get()
        )


def _check(call, paths: Paths, command: str, options: Options) -> None:
    if call(paths, command, options):
        raise PathError("the step did not succeed")


def _txn(
    paths: Paths,
    scope: str,
    command: str,
    ops: list[dict[str, object]],
    options: Options,
) -> None:
    txn.run(
        paths,
        scope,
        command,
        ops,
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )


def _migrate_modules(paths: Paths, command: str, options: Options) -> None:
    document, _ = local_toml.read(paths)
    local = document.unwrap()
    all_modules = modules.load_all(paths)
    if "modules" not in local:
        _infer_linked(paths, all_modules, command, options)
    elif (listed := selection.listed(document)) is not None:
        mapped = modules.renamed(all_modules, listed)
        if mapped != listed:
            present = {module.name for module in all_modules}
            for old, successors in modules.RENAMED:
                if old in listed and old not in present:
                    message = (
                        f"renamed {old} to {', '.join(successors)}"
                        if successors
                        else f"{old} was removed"
                    )
                    options.log("info", message, scope="update")
            _txn(
                paths,
                "modules",
                command,
                [selection.enabled_op(paths, mapped)],
                options,
            )
    dropped = [f"[{name}]" for name in ("input", "idle") if name in local]
    if dropped:
        options.log(
            "warn",
            f"local.toml sets {' and '.join(dropped)}, which othala no longer reads; set them in System Settings",
            scope="update",
        )


def _infer_linked(
    paths: Paths, all_modules: list[modules.Module], command: str, options: Options
) -> None:
    machine = modules.distro()
    old = Path(link.normalize(str(Path(paths.root, "stow"))))
    candidates = link.StowDir.modules(
        paths, all_modules, (module.name for module in all_modules), machine
    )
    fs = TxnFs(paths)
    used = []
    for name, home in candidates.homes.items():
        for rel in candidates.tree(name).files:
            loc = Loc("home", rel)
            if (was := fs.readlink(loc)) is None:
                continue
            target = Path(link.resolve(link.normalize(fs.abs(loc)), was))
            if target.is_relative_to(link.normalize(home)) or target.is_relative_to(
                old / name
            ):
                used.append(name)
                break
    if not used:
        return
    used.extend(
        m.name
        for m in all_modules
        if m.runs_here(machine) and not Path(m.home).exists()
    )
    names = sorted(modules.closure(all_modules, used))
    options.log(
        "info",
        f"enabling the modules this machine is linked to: {' '.join(names)}",
        scope="update",
    )
    stow = link.StowDir.modules(paths, all_modules, names, machine)
    packages = stow.packages()
    plan = link.link(paths, stow, packages, link.stamp())
    planned = {change.link for change in plan.changes}
    for relative in sorted({d for p in packages for d in stow.tree(p).dirs}):
        directory = Loc("home", relative)
        if relative and fs.lstat(directory) is None:
            continue
        for name in fs.listdir(directory):
            rel = f"{relative}/{name}" if relative else name
            loc = Loc("home", rel)
            if rel in planned or (was := fs.readlink(loc)) is None:
                continue
            target = Path(link.resolve(link.normalize(fs.abs(loc)), was))
            if target.is_relative_to(old) and not target.exists():
                plan.changes.append(link.Change("stale", rel, was=was))
                planned.add(rel)
    _txn(
        paths,
        "link",
        command,
        [selection.enabled_op(paths, names), *plan.ops()],
        options,
    )


def _upgrade(paths: Paths, command: str, options: Options) -> None:
    if _proc.which("pacman") is None:
        options.log(
            "warn",
            "pacman is missing; skipping the system upgrade (config repo SPECS.md §9)",
            scope="pkg",
        )
        return
    if helper := recipe._helper():
        tool = {"tool": "helper", "name": helper}
    else:
        options.log(
            "warn",
            "no AUR helper found; AUR packages will not be upgraded",
            scope="pkg",
        )
        tool = {"tool": "pacman"}
    op: dict[str, object] = {
        "op": "system_upgrade",
        "tool": tool,
        "noconfirm": options.yes or recipe._flag("OTHALA_NOCONFIRM"),
    }
    _txn(paths, "pkg", command, [op], options)


def packages(
    paths: Paths,
    command: str,
    options: Options,
    names: Sequence[str] = (),
    scope: str = "packages",
) -> None:
    """Install what `names` (default: every enabled module) declare, with what they require."""
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    if machine is None:
        raise PathError("this distribution has no package lists")
    names = names or selection.enabled(paths, all_modules, machine)
    chosen_options = selection.module_options(paths, all_modules)
    ops = recipe.install_ops(
        paths,
        all_modules,
        names,
        machine,
        partial(options.log, scope=scope),
        yes=options.yes,
        module_options=chosen_options,
    )
    _txn(paths, "packages", command, ops, options)


def _recipes(paths: Paths, command: str, options: Options) -> None:
    machine = modules.distro()
    if machine is None:
        return
    all_modules = modules.load_all(paths)
    chosen_options = selection.module_options(paths, all_modules)
    ops: list[dict[str, object]] = []
    pulled: set[Loc] = set()
    for name in selection.enabled(paths, all_modules, machine):
        module = modules.find(all_modules, name)
        for spec in module.all_recipes(chosen_options.get(name)):
            if not spec.applies(machine):
                continue
            if spec.kind == "npm":
                prefix = (
                    recipe._home("prefix", spec.prefix).wire() if spec.prefix else None
                )
                ops.append(
                    {
                        "op": "npm_update",
                        "packages": list(spec.packages),
                        "manager": spec.manager,
                        "prefix": prefix,
                    }
                )
            elif spec.kind == "uv":
                ops.append({"op": "uv_update", "packages": list(spec.packages)})
            elif spec.kind == "flatpak":
                ops.append(
                    {
                        "op": "flatpak_update",
                        "remote": spec.remote,
                        "packages": list(spec.packages),
                    }
                )
            elif spec.kind == "git":
                dest = recipe._home("dest", spec.dest)
                if dest not in pulled:
                    ops.append({"op": "pull_in", "dest": dest.wire()})
                    pulled.add(dest)
    _txn(paths, "recipe", command, ops, options)
