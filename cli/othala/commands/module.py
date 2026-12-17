"""List modules and change this machine's enabled list."""

import json
import sys
from collections.abc import Sequence

from ..context import Options, interactive, mutating
from ..errors import UsageError
from ..link import merge
from ..link.plan import StowDir
from ..modules import catalog as modules
from ..modules import change as module_change
from ..modules import recipe, selection
from ..modules.catalog import Module, ModuleError
from ..paths import Paths
from ..sysio import proc as _proc
from ..ui import prompt as _prompt
from ..ui.caps import Caps
from ..ui.style import BOLD, GREEN, dim, paint


def list_modules(paths: Paths, *, as_json: bool, caps: Caps) -> str:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    here = selection.available(all_modules, machine)
    on = set(selection.enabled(paths, all_modules, machine))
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
            mark = paint(caps, GREEN, "*") if module.name in on else " "
            note = ""
            if not module.runs_here(machine):
                note = " (does not run on this machine)"
            elif module.name not in here:
                note = " (requires modules unavailable on this machine)"
            if module.name in expanded:
                note += " (shown above)"
            lines.append(
                f"{prefix}{edge}{mark} {paint(caps, BOLD, module.name)} "
                f"{dim(caps, f'({module.layer})')}  {module.label}{note and dim(caps, note)}"
            )
            if children[module.name] and module.name not in expanded:
                expanded.add(module.name)
                branch(children[module.name], prefix + ("    " if last else "│   "))

    branch(roots, "")
    return "\n".join(lines) + "\n"


def show_module(paths: Paths, name: str, *, caps: Caps) -> str:
    all_modules = modules.load_all(paths)
    module = modules.find(all_modules, name)
    machine = modules.distro()
    on = selection.enabled(paths, all_modules, machine)
    chosen_all = selection.module_options(paths, all_modules)
    chosen = chosen_all.get(name)
    state = paint(caps, GREEN, "enabled") if name in on else "not enabled"
    if name not in on and not module.runs_here(machine):
        state += "; its layer does not run on this machine"
    needs = modules.closure(all_modules, [name])[:-1]
    recipes = [
        recipe.describe(step, machine)
        for step in module.install
        if machine is not None and step.applies(machine)
    ]
    stow = StowDir.modules(paths, all_modules, [name], machine, options={name: ()})
    links = sorted(rel for pkg in stow.packages() for rel in stow.tree(pkg).files)
    overlay_links: list[str] = []
    for peer, overlay_home in module.overlays:
        overlay_stow = StowDir(paths, {peer: overlay_home}, {}, [], {})
        for rel in sorted(overlay_stow.tree(peer).files):
            overlay_links.append(f"~/{rel} (with {peer})")
    all_links = [*(f"~/{rel}" for rel in links), *overlay_links]
    merged = merge.targets(paths, module)
    active_services = module.user_services(chosen)

    def key(label: str, value: str) -> str:
        return f"{paint(caps, BOLD, f'{label}:')}{' ' * (10 - len(label))}{value}"

    lines = [
        f"{paint(caps, BOLD, name)} {dim(caps, f'({module.layer})')}: {module.label}",
        module.description,
        key("status", state),
        key("requires", " ".join(needs) or "none"),
        key("service", " ".join(active_services) or "none"),
    ]
    if module.system_service is not None:
        lines.append(key("system", module.system_service))
    if module.system_env is not None:
        base_env = " ".join(f"{k}={v}" for k, v in module.system_env.env)
        env_text = (
            f"/etc/{module.system_env.file} ({base_env})"
            if base_env
            else f"/etc/{module.system_env.file}"
        )
        lines.append(key("env", env_text))
    lines.extend(
        [
            key("install", "" if recipes else "none"),
            *(f"  {line}" for line in recipes),
            key("links", "" if all_links else "none"),
            *(f"  {line}" for line in all_links),
            key("merges", "" if merged else "none"),
            *(f"  ~/{rel}" for rel in merged),
        ]
    )
    if module.options:
        active_names = {opt.name for opt in module.active_options(chosen)}
        lines.append(key("options", ""))
        for opt in module.options:
            mark = paint(caps, GREEN, "on") if opt.name in active_names else "off"
            lines.append(f"  {opt.name} [{mark}]  {opt.label}")
            for step in opt.install:
                if machine is not None and step.applies(machine):
                    lines.append(f"    install: {recipe.describe(step, machine)}")
            if opt.service is not None:
                lines.append(f"    service: {opt.service}")
            if opt.home is not None:
                opt_stow = StowDir(paths, {opt.name: opt.home}, {}, [], {})
                for rel in sorted(opt_stow.tree(opt.name).files):
                    lines.append(f"    link:    ~/{rel}")
            if opt.system_env:
                pairs = " ".join(f"{k}={v}" for k, v in opt.system_env)
                lines.append(f"    env:     {pairs}")
    lines.append("")
    return "\n".join(lines)


def service(paths: Paths, name: str, verb: str, options: Options) -> int:
    """`systemctl --user <verb> <the module's service>`; the exit code."""
    all_modules = modules.load_all(paths)
    module = modules.find(all_modules, name)
    chosen = selection.module_options(paths, all_modules).get(name)
    units = module.user_services(chosen)
    if not units:
        raise ModuleError(f"module {name} has no service")
    if verb == "status":
        status = 0
        for unit in units:
            out = _proc.run(["systemctl", "--user", verb, unit])
            sys.stdout.buffer.write(out.stdout)
            code = out.code if out.code is not None and 0 <= out.code <= 255 else 1
            if code != 0 and status == 0:
                status = code
        return status
    # A unit linked since the last reload, or a quadlet's generated one, is unknown until then.
    for unit in units:
        if verb in ("start", "enable"):
            module_change.systemctl(options, [["daemon-reload"], [verb, unit]])
        else:
            module_change.systemctl(options, [[verb, unit]])
    return 0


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
        on = selection.enabled(paths, all_modules, machine)
        if add:
            here = selection.available(all_modules, machine)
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
        (module_change.add if add else module_change.rm)(paths, names, command, options)
