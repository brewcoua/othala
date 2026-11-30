"""What installing a module would still have to do.

This port runs no install recipe. `module add` calls `pending` and refuses a
module with work left, instead of enabling it half set up; a machine that has
everything already, which is how a module that was installed by hand or by the
Rust othala looks, goes through.
"""

import os
from collections.abc import Sequence

from . import _proc, local_toml, modules
from ._fsread import lstat
from .modules import Distro, Module, ModuleError, Recipe
from .paths import Paths


def _extras(paths: Paths) -> list[str]:
    document, _ = local_toml.read(paths)
    section = document.unwrap().get("packages")
    listed = section.get("extra") if isinstance(section, dict) else None
    if listed is None:
        return []
    if not isinstance(listed, list) or not all(isinstance(n, str) for n in listed):
        raise ModuleError("[packages] extra must be a list of package names")
    for name in listed:
        try:
            modules.check_package(name)
        except modules._Bad as error:
            raise ModuleError(f"in [packages] extra: {error}") from error
    return listed


def _missing_packages(
    paths: Paths, declared: Sequence[modules.Package], machine: Distro
) -> list[str]:
    extra = _extras(paths)
    if machine == "arch":
        if _proc.which("pacman") is None:
            raise ModuleError(
                "pacman is missing; it is needed to install packages on Arch"
            )
        have = set(_proc.run(["pacman", "-Qq"]).lines())
        names = [p.name for p in declared] + extra
        return sorted({n for n in names if n not in have})
    if _proc.which("dnf") is None:
        raise ModuleError("dnf is missing; it is needed to install packages on Fedora")
    wanted = {p.name for p in declared if not p.aur} | set(extra)
    if not wanted:
        return []
    out = _proc.run(["rpm", "-q", "--qf", "%{NAME}\\n", *sorted(wanted)])
    return sorted(wanted - set(out.lines()))


def _npm_missing(paths: Paths, recipe: Recipe) -> list[str]:
    prefix = ".local"
    if recipe.prefix is not None:
        prefix = modules.home_rel("prefix", recipe.prefix)
    below = "node_modules" if recipe.manager == "pnpm" else "lib/node_modules"
    return [
        name
        for name in recipe.packages
        if lstat(os.path.join(paths.home, prefix, below, name)) is None
    ]


def _same_url(a: str, b: str) -> bool:
    def norm(url: str) -> str:
        return url.strip().rstrip("/").removesuffix(".git")

    return norm(a) == norm(b)


def _cloned(paths: Paths, recipe: Recipe) -> bool:
    dest = os.path.join(paths.home, modules.home_rel("dest", recipe.dest))
    if not os.path.isdir(dest) or not os.path.exists(os.path.join(dest, ".git")):
        return False
    out = _proc.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            dest,
            "remote",
            "get-url",
            "origin",
        ]
    )
    return out.code == 0 and _same_url(
        out.stdout.decode(errors="replace"), recipe.url or ""
    )


def pending(
    paths: Paths, all_modules: Sequence[modules.Module], name: str, machine: Distro
) -> list[str]:
    """What is left to install for `name` and what it requires; empty when nothing."""
    todo: list[str] = []
    declared: list[modules.Package] = []
    chosen: list[Module] = [
        modules.find(all_modules, n) for n in modules.closure(all_modules, [name])
    ]
    for module in chosen:
        declared.extend(module.packages(machine))
        for recipe in module.install:
            if not recipe.applies(machine):
                continue
            match recipe.kind:
                case "npm":
                    if missing := _npm_missing(paths, recipe):
                        todo.append(f"{module.name}: npm packages {' '.join(missing)}")
                case "git":
                    if not _cloned(paths, recipe):
                        todo.append(f"{module.name}: the clone at {recipe.dest}")
                case "repo":
                    todo.append(f"{module.name}: the repository {recipe.repo_url}")
                case "release":
                    # Rust reinstalls the publisher's latest version on every run.
                    todo.append(f"{module.name}: a release download")
    if missing := _missing_packages(paths, declared, machine):
        todo.insert(0, f"packages {' '.join(missing)}")
    return todo
