"""Which modules this machine uses: the enabled list in local.toml, and what can run here."""

import json
import logging
from collections.abc import Sequence

from tomlkit.toml_document import TOMLDocument

from ..paths import Paths
from . import catalog as modules
from . import local_toml
from .catalog import Distro, Module, ModuleError

_LOG = logging.getLogger(__name__)


def name_error(name: str) -> str:
    return (
        f"invalid module name {json.dumps(name, ensure_ascii=False)}: use lowercase "
        "letters, digits, '-' and '_', starting with a letter or digit"
    )


def listed(document: TOMLDocument) -> list[str] | None:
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


def listed_options(document: TOMLDocument) -> dict[str, list[str]]:
    """`[modules.options]` in local.toml: module name -> list of enabled option names."""
    section = document.unwrap().get("modules")
    if not isinstance(section, dict) or "options" not in section:
        return {}
    raw = section["options"]
    if not isinstance(raw, dict):
        raise ModuleError("[modules.options] in local.toml is not a table")
    out: dict[str, list[str]] = {}
    for module_name, chosen in raw.items():
        if not isinstance(module_name, str) or not modules.valid_name(module_name):
            raise ModuleError(name_error(str(module_name)))
        if not isinstance(chosen, list):
            raise ModuleError(
                f"[modules.options] {module_name} in local.toml is not a list"
            )
        names: list[str] = []
        for item in chosen:
            if not isinstance(item, str):
                raise ModuleError(
                    f"[modules.options] {module_name} in local.toml holds a non-string"
                )
            if not modules.valid_name(item):
                raise ModuleError(
                    f"invalid option name {json.dumps(item, ensure_ascii=False)} for module {module_name}"
                )
            if item not in names:
                names.append(item)
        out[module_name] = names
    return out


def resolved_options(
    all_modules: Sequence[Module], configured: dict[str, list[str]]
) -> dict[str, list[str]]:
    """Active option names per module that declares options (configured, else defaults)."""
    out: dict[str, list[str]] = {}
    for module in all_modules:
        if not module.options:
            continue
        if module.name in configured:
            declared = {opt.name for opt in module.options}
            for item in configured[module.name]:
                if item not in declared:
                    _LOG.warning(
                        "skipping option %s for module %s: manifest declares no such option",
                        item,
                        module.name,
                    )
            out[module.name] = [
                opt.name for opt in module.active_options(configured[module.name])
            ]
        else:
            out[module.name] = [opt.name for opt in module.options if opt.default]
    return out


def module_options(paths: Paths, all_modules: Sequence[Module]) -> dict[str, list[str]]:
    document, _ = local_toml.read(paths)
    return resolved_options(all_modules, listed_options(document))


def enabled(
    paths: Paths, all_modules: Sequence[Module], machine: Distro | None
) -> list[str]:
    document, _ = local_toml.read(paths)
    return modules.enabled(all_modules, machine, listed(document))


def available(all_modules: Sequence[Module], machine: Distro | None) -> set[str]:
    """Modules that can run here with all their prerequisites."""
    by_name = {module.name: module for module in all_modules}
    here: set[str] = set()
    for name in modules.closure(all_modules, list(by_name)):
        module = by_name[name]
        if module.runs_here(machine) and here.issuperset(module.requires):
            here.add(name)
    return here


def validate_available(
    all_modules: Sequence[Module], names: Sequence[str], machine: Distro | None
) -> None:
    for name in modules.closure(all_modules, names):
        module = modules.find(all_modules, name)
        if not module.runs_here(machine):
            raise ModuleError(
                f"module {name} is in the {module.layer} layer, which does not run on this machine",
                "othala module list shows which layers do",
            )


def enabled_op(paths: Paths, names: list[str]) -> dict[str, object]:
    document, exists = local_toml.read(paths)
    local_toml.put(document, ["modules", "enabled"], names)
    return {
        "op": "write_file",
        "loc": {"root": "config", "rel": "local.toml"},
        "content": local_toml.render(document, exists).encode(),
        "mode": 0o644,
    }
