"""List modules and change this machine's enabled list."""

import json
import sys
from collections.abc import Sequence
from functools import partial

from tomlkit.toml_document import TOMLDocument

from . import (
    _proc,
    _prompt,
    emit_ops,
    link,
    local_toml,
    merge,
    modules,
    recipe,
    render,
    txn,
)
from ._theme_files import UsageError
from .cmd_txn import Options, interactive, mutating
from .link import StowDir
from .modules import Distro, Module, ModuleError, Recipe
from .paths import Paths
from .resolve import read_state


def name_error(name: str) -> str:
    return (
        f"invalid module name {json.dumps(name, ensure_ascii=False)}: use lowercase "
        "letters, digits, '-' and '_', starting with a letter or digit"
    )


def _listed(document: TOMLDocument) -> list[str] | None:
    section = document.unwrap().get("modules")
    if not isinstance(section, dict) or "enabled" not in section:
        return None
    listed = section["enabled"]
    if not isinstance(listed, list):
        raise ModuleError("[modules] enabled in local.toml is not a list")
    for name in listed:
        if not isinstance(name, str):
            raise ModuleError("[modules] enabled in local.toml holds a non-string")
        if not modules.valid_name(name):
            raise ModuleError(name_error(name))
    return listed


def enabled(
    paths: Paths, all_modules: Sequence[Module], machine: Distro | None
) -> list[str]:
    document, _ = local_toml.read(paths)
    return modules.enabled(all_modules, machine, _listed(document))


def available(all_modules: Sequence[Module], machine: Distro | None) -> set[str]:
    """Modules that can run here with all their prerequisites."""
    by_name = {module.name: module for module in all_modules}
    here: set[str] = set()
    for name in modules.closure(all_modules, list(by_name)):
        module = by_name[name]
        if module.runs_here(machine) and here.issuperset(module.requires):
            here.add(name)
    return here


def list_modules(paths: Paths, *, as_json: bool) -> str:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    here = available(all_modules, machine)
    on = set(enabled(paths, all_modules, machine))
    if as_json:
        rows = [
            {
                "name": module.name,
                "layer": module.layer,
                "label": module.label,
                "description": module.description,
                "enabled": module.name in on,
                "runs_here": module.runs_here(machine),
                "requires": module.requires,
            }
            for module in all_modules
        ]
        return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"

    children: dict[str, list[Module]] = {module.name: [] for module in all_modules}
    roots: list[Module] = []
    for module in all_modules:
        if not module.requires:
            roots.append(module)
        for required in set(module.requires):
            children[required].append(module)

    lines = ["."]
    expanded: set[str] = set()

    def branch(group: list[Module], prefix: str) -> None:
        for index, module in enumerate(group):
            last = index == len(group) - 1
            edge = "└── " if last else "├── "
            mark = "*" if module.name in on else " "
            note = ""
            if not module.runs_here(machine):
                note = " (does not run on this machine)"
            elif module.name not in here:
                note = " (requires modules unavailable on this machine)"
            if module.name in expanded:
                note += " (shown above)"
            lines.append(
                f"{prefix}{edge}{mark} {module.name} ({module.layer})  {module.label}{note}"
            )
            if children[module.name] and module.name not in expanded:
                expanded.add(module.name)
                branch(children[module.name], prefix + ("    " if last else "│   "))

    branch(roots, "")
    return "\n".join(lines) + "\n"


def _recipe_line(recipe: Recipe, machine: Distro) -> str:
    match recipe.kind:
        case "pkg":
            manager, packages = (
                ("pacman", recipe.arch) if machine == "arch" else ("dnf", recipe.fedora)
            )
            names = " ".join(p.name + (" (aur)" if p.aur else "") for p in packages)
            return f"pkg ({manager}): {names}"
        case "npm":
            dest = f" into {recipe.prefix}" if recipe.prefix is not None else ""
            return f"{recipe.manager}: {' '.join(recipe.packages)}{dest}"
        case "uv":
            python = f" (python {recipe.python})" if recipe.python else ""
            return f"uv tool: {' '.join(recipe.packages)}{python}"
        case "git":
            return f"git: {recipe.url} into {recipe.dest}"
        case "repo":
            return f"repo: {recipe.repo_url}"
        case _:
            if isinstance(recipe.version, str):
                latest = recipe.version
                origin = recipe.url or latest
            elif "manifest" in recipe.version:
                latest = origin = recipe.version["manifest"]
                return f"release: from {origin}, version from its manifest, verified by the manifest's sha512 (unsigned)"
            else:
                github = recipe.version["github"]
                latest = f"latest release of {github}"
                origin = recipe.url or f"github.com/{github}"
            if recipe.verify is None:
                check = "GitHub digest when published, else unverified"
            elif "manifest" in recipe.verify:
                key = recipe.verify["manifest"]["fingerprint"].upper()
                check = f"signed manifest, key {key}"
            else:
                check = "checksum file"
            return f"release: from {origin}, version from {latest}, verified by {check}"


def show_module(paths: Paths, name: str) -> str:
    all_modules = modules.load_all(paths)
    module = modules.find(all_modules, name)
    machine = modules.distro()
    on = enabled(paths, all_modules, machine)
    state = "enabled" if name in on else "not enabled"
    if name not in on and not module.runs_here(machine):
        state += "; its layer does not run on this machine"
    needs = modules.closure(all_modules, [name])[:-1]
    recipes = [
        _recipe_line(recipe, machine)
        for recipe in module.install
        if machine is not None and recipe.applies(machine)
    ]
    stow = StowDir.modules(paths, all_modules, [name], machine)
    links = sorted(rel for pkg in stow.packages() for rel in stow.tree(pkg).files)
    merged = merge.targets(paths, module)
    return "\n".join(
        [
            f"{name} ({module.layer}): {module.label}",
            module.description,
            f"status:    {state}",
            f"requires:  {' '.join(needs) or 'none'}",
            f"service:   {module.service if module.service is not None else 'none'}",
            f"emitters:  {' '.join(module.emit) or 'none'}",
            f"install:   {'' if recipes else 'none'}",
            *(f"  {line}" for line in recipes),
            f"links:     {'' if links else 'none'}",
            *(f"  ~/{rel}" for rel in links),
            f"merges:    {'' if merged else 'none'}",
            *(f"  ~/{rel}" for rel in merged),
            "",
        ]
    )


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
    _validate_available(all_modules, todo, machine)
    return todo


def _validate_available(
    all_modules: Sequence[Module], names: Sequence[str], machine: Distro | None
) -> None:
    for name in modules.closure(all_modules, names):
        module = modules.find(all_modules, name)
        if not module.runs_here(machine):
            raise ModuleError(
                f"module {name} is in the {module.layer} layer, which does not run on this machine",
                "othala module list shows which layers do",
            )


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


def _systemctl(options: Options, calls: Sequence[Sequence[str]]) -> None:
    """`systemctl --user` with each argument list in turn, or what would run under `--dry-run`."""
    for args in calls:
        argv = ["systemctl", "--user", *args]
        if options.dry_run:
            options.log("info", f"would run {_proc.display(argv)}", scope="module")
        else:
            _proc.check(argv)


def service(paths: Paths, name: str, verb: str, options: Options) -> int:
    """`systemctl --user <verb> <the module's service>`; the exit code."""
    unit = modules.find(modules.load_all(paths), name).service
    if unit is None:
        raise ModuleError(f"module {name} has no service")
    if verb == "status":
        out = _proc.run(["systemctl", "--user", verb, unit])
        sys.stdout.buffer.write(out.stdout)
        return out.code if out.code is not None and 0 <= out.code <= 255 else 1
    # A unit linked since the last reload, or a quadlet's generated one, is unknown until then.
    if verb in ("start", "enable"):
        _systemctl(options, [["daemon-reload"], [verb, unit]])
    else:
        _systemctl(options, [[verb, unit]])
    return 0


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
    """One module, in one transaction: the list in local.toml, its links, merges and emitters."""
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

    stow = StowDir.modules(paths, all_modules, [module.name], machine)
    plan = link.link(paths, stow, stow.packages(), link.stamp())
    for message in plan.conflicts(paths, dry_run=options.dry_run):
        options.log("warn", message, scope="module")
    ops.extend(plan.ops())
    ops.extend(merged.ops())

    if module.emit:
        state = read_state(paths)
        if state is not None:
            ops.extend(
                emit_ops.render_ops(
                    paths, state, [render.find(paths, name) for name in module.emit]
                )
            )
        else:
            ops.extend(emit_ops.fallback_ops(paths, [module.name]))
            options.log(
                "info",
                f"no preset is active, so {module.name} gets its fallback files; run othala preset use <name>",
                scope="module",
            )
    _run_txn(paths, command, ops, options)
    if not options.dry_run:
        options.log("info", f"enabled {module.name}", scope="module")


def enabled_op(paths: Paths, names: list[str]) -> dict[str, object]:
    document, exists = local_toml.read(paths)
    local_toml.put(document, ["modules", "enabled"], names)
    return {
        "op": "write_file",
        "loc": {"root": "config", "rel": "local.toml"},
        "content": local_toml.render(document, exists).encode(),
        "mode": 0o644,
    }


def _add(
    paths: Paths,
    names: Sequence[str],
    command: str,
    options: Options,
    *,
    initial: list[str] | None = None,
) -> None:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    on = enabled(paths, all_modules, machine) if initial is None else initial
    todo = _newly_enabled(all_modules, names, on, machine, options)
    for name in todo:
        module = modules.find(all_modules, name)
        _enable(paths, all_modules, module, on, command, options)
        # Linked and installed either way: a service that will not start is a warning, not a rollback.
        if module.service is not None:
            try:
                _systemctl(
                    options, [["daemon-reload"], ["enable", "--now", module.service]]
                )
            except _proc.ProcError as error:
                options.log(
                    "warn",
                    f"{module.service} did not start: {error.chain()}; othala module start {name} retries",
                    scope="module",
                )


def _rm(paths: Paths, names: Sequence[str], command: str, options: Options) -> None:
    all_modules = modules.load_all(paths)
    document, _ = local_toml.read(paths)
    on = modules.enabled(all_modules, modules.distro(), _listed(document))
    for name in _newly_disabled(all_modules, names, on, options):
        module = modules.find(all_modules, name)
        # Before its unit files go: a running unit would outlive them.
        if module.service is not None:
            try:
                _systemctl(options, [["disable", "--now", module.service]])
            except _proc.ProcError as error:
                options.log(
                    "warn",
                    f"{module.service} was not stopped: {error.chain()}",
                    scope="module",
                )
        on = [n for n in on if n != name]
        stow = StowDir.modules(paths, all_modules, [name], modules.distro())
        ops: list[dict[str, object]] = [
            enabled_op(paths, on),
            *link.unlink(paths, stow, stow.packages()).ops(),
        ]
        _run_txn(paths, command, ops, options)
        if not options.dry_run:
            options.log(
                "info", f"disabled {name}; its packages stay installed", scope="module"
            )


def change(
    paths: Paths,
    names: Sequence[str],
    command: str,
    options: Options,
    *,
    add: bool,
) -> None:
    """Enable or disable modules, holding one lock through planning and apply."""
    if not names:
        verb = "add" if add else "rm"
        if options.yes or not interactive(options):
            raise UsageError(f"usage: othala module {verb} <name>…")
        all_modules = modules.load_all(paths)
        machine = modules.distro()
        on = enabled(paths, all_modules, machine)
        if add:
            here = available(all_modules, machine)
            choices = [m for m in all_modules if m.name in here and m.name not in on]
        else:
            choices = [m for m in all_modules if m.name in on]
        action = "enabled" if add else "disabled"
        if not choices:
            options.log("info", f"no modules can be {action}", scope="module")
            return
        try:
            picked = _prompt.multi_select(
                f"which modules should be {action}?",
                [f"{m.name}  {m.label}" for m in choices],
            )
        except _prompt.PromptError as error:
            raise ModuleError(str(error)) from None
        if not picked:
            return
        names = [choices[i].name for i in picked]
    with mutating(paths, options):
        (_add if add else _rm)(paths, names, command, options)
