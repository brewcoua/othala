"""List modules and change this machine's enabled list."""

import json
from collections.abc import Sequence
from os.path import join

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import Table
from tomlkit.toml_document import TOMLDocument

from . import _theme_files, modules, txn
from ._fsread import show, walk
from .cmd_txn import Options, recover
from .link import StowDir
from .modules import Distro, Module, ModuleError, Recipe
from .paths import Paths

_HEADER = (
    "# othala machine configuration (config repo SPECS.md §9).\n"
    '# The [overrides] sections below are written by "othala theme set".\n'
)


def name_error(name: str) -> str:
    return (
        f"invalid module name {json.dumps(name, ensure_ascii=False)}: use lowercase "
        "letters, digits, '-' and '_', starting with a letter or digit"
    )


def _read_local(paths: Paths) -> tuple[TOMLDocument, bool]:
    text = _theme_files.read(paths.config, "local.toml")
    try:
        return tomlkit.parse((text or "").removeprefix("\ufeff")), text is not None
    except TOMLKitError as error:
        raise ModuleError(
            f"could not read {paths.local_toml}; "
            f"see config repo SPECS.md §9 for the supported syntax: {error}"
        ) from error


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
    document, _ = _read_local(paths)
    return modules.enabled(all_modules, machine, _listed(document))


def list_modules(paths: Paths, *, as_json: bool) -> str:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    on = enabled(paths, all_modules, machine)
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

    lines = []
    width = max((len(module.name) for module in all_modules), default=0)
    for layer in modules.LAYERS:
        group = [module for module in all_modules if module.layer == layer]
        if not group:
            continue
        note = (
            ""
            if modules.layer_runs_here(layer, machine)
            else " (does not run on this machine)"
        )
        lines.append(f"{layer}{note}\n")
        for module in group:
            mark = "*" if module.name in on else " "
            lines.append(f"  {mark} {module.name:{width}}  {module.label}\n")
    return "".join(lines)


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
        case "git":
            return f"git: {recipe.url} into {recipe.dest}"
        case "repo":
            return f"repo: {recipe.repo_url}"
        case _:
            if isinstance(recipe.version, str):
                latest = recipe.version
                origin = recipe.url or latest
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
    merged = []
    top = join(module.dir, "merge")
    for rel, kind in walk(top):
        if kind == "file":
            merged.append(rel)
        elif kind != "dir":
            raise ModuleError(
                f"{show(join(top, rel), paths.home)} is not a file; merge/ holds files"
            )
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
    for name in todo:
        module = modules.find(all_modules, name)
        if not module.runs_here(machine):
            raise ModuleError(
                f"module {name} is in the {module.layer} layer, which does not run on this machine",
                "othala module list shows which layers do",
            )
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
    going = [name for name in reversed(on) if name in names]
    for module in all_modules:
        if module.name in on and module.name not in going:
            for required in module.requires:
                if required in going:
                    raise ModuleError(
                        f"module {required} is required by {module.name}, which stays enabled",
                        f"run othala module rm {module.name} {required} to remove both",
                    )
    return going


def change(
    paths: Paths,
    names: Sequence[str],
    command: str,
    options: Options,
    *,
    add: bool,
) -> None:
    if not options.dry_run:
        recover(paths, options)
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    document, exists = _read_local(paths)
    on = modules.enabled(all_modules, machine, _listed(document))
    if add:
        changed = _newly_enabled(all_modules, names, on, machine, options)
        on.extend(changed)
    else:
        changed = _newly_disabled(all_modules, names, on, options)
        on = [name for name in on if name not in changed]
    if not changed:
        return

    section = document.get("modules")
    if not isinstance(section, Table):
        if "modules" in document:
            del document["modules"]
        document.add(tomlkit.nl())
        section = tomlkit.table()
        document.add("modules", section)
    section["enabled"] = on
    text = ("" if exists else _HEADER) + document.as_string()
    op = {
        "op": "write_file",
        "loc": {"root": "config", "rel": "local.toml"},
        "content": text.encode(),
        "mode": 0o644,
    }
    summary = txn.run(paths, "module", command, [op], dry_run=options.dry_run)
    for what in summary.plan:
        options.log("plan", what, scope="module")
    if not options.dry_run:
        for name in changed:
            message = (
                f"enabled {name}"
                if add
                else f"disabled {name}; its packages stay installed"
            )
            options.log("info", message, scope="module")
