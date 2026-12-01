"""Choose modules and configure the desktop they make."""

import os
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path

from . import (
    _proc,
    _prompt,
    _txn_login,
    assets,
    cmd_bootstrap,
    cmd_module,
    cmd_steps,
    cmd_theme,
    link,
    local_toml,
    modules,
    render,
    theme,
    theme_apply,
    txn,
)
from ._txn_fs import Loc, TxnFs
from .cmd_txn import Options, _confirm, interactive, mutating
from .paths import PathError, Paths
from .resolve import read_local

ORDER = (
    "checkout",
    "modules",
    "assets",
    "index",
    "layout",
    "theme",
    "plugins",
    "services",
    "defaults",
    "login-shell",
)
_GATES = {
    "assets": "theme",
    "index": "theme",
    "theme": "theme",
    "layout": "plasma",
    "services": "plasma",
    "defaults": "plasma",
    "plugins": "nvim",
    "login-shell": "zsh",
}
_UNITS = (
    "foot-server.socket",
    "pipewire.socket",
    "pipewire-pulse.socket",
    "wireplumber.service",
    "gpg-agent.socket",
)
_IMAGES = (
    "png",
    "jpeg",
    "gif",
    "webp",
    "bmp",
    "tiff",
    "svg+xml",
    "avif",
    "heif",
    "jxl",
)
_VIDEOS = ("mp4", "webm", "x-matroska", "quicktime", "x-msvideo", "mpeg", "ogg", "3gpp")


def _enabled(paths: Paths) -> list[str]:
    return cmd_module.enabled(paths, modules.load_all(paths), modules.distro())


def run(
    paths: Paths,
    command: str,
    options: Options,
    *,
    names: Sequence[str],
    preset: str | None,
    start: str | None,
    only: str | None,
) -> None:
    with mutating(paths, options):
        todo, done = cmd_steps.selected(paths, "setup", ORDER, start, only, options)
        with cmd_steps.open_log(paths, "setup", options) as log:
            on = None
            if "modules" not in todo:
                try:
                    on = _enabled(paths)
                except cmd_steps.STEP_ERRORS:
                    pass  # The checkout step may still make the modules readable.
            total = sum(
                step not in _GATES or on is None or _GATES[step] in on for step in todo
            )
            steps = cmd_steps.Steps("setup", options, total, log)
            for index, step in enumerate(todo):
                gate = _GATES.get(step)
                if (
                    not only
                    and gate
                    and gate not in (on if on is not None else _enabled(paths))
                ):
                    options.log(
                        "debug",
                        f"skipping {step}: {gate} is not enabled",
                        scope="setup",
                    )
                else:
                    steps.next(step)
                    resume = (
                        f"fix it, then run othala setup (or othala setup --from {step})"
                    )
                    if step == "checkout":
                        paths = steps.must(
                            resume,
                            partial(cmd_bootstrap.checkout, paths, command, options),
                        )
                        if options.dry_run and not Path(paths.root).exists():
                            break
                    elif step == "modules":
                        on = steps.must(
                            resume, partial(_modules, paths, names, command, options)
                        )
                        steps.total = steps.number + sum(
                            _GATES.get(item) in on for item in todo[index + 1 :]
                        )
                    elif step == "layout":
                        if not _layout(paths, options):
                            if step in done:
                                done.remove(step)
                            cmd_steps.record(paths, "setup", done, options)
                            continue
                    else:
                        steps.must(
                            resume,
                            partial(_run_step, step, paths, preset, command, options),
                        )
                if step not in done:
                    done.append(step)
                cmd_steps.record(paths, "setup", done, options)
            options.log(
                "info", "setup complete; othala doctor checks the result", scope="setup"
            )


def _dim(options: Options, text: str) -> str:
    """`text` dimmed when stderr takes colour, as Rust's `dim` does for the picker rows."""
    env = os.environ
    color = options.color
    if color == "auto" and env.get("OTHALA_COLOR") in ("always", "never"):
        color = env["OTHALA_COLOR"]
    forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
    terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
    use = not env.get("NO_COLOR") and (
        color == "always" or (color == "auto" and (forced or terminal))
    )
    return f"\x1b[2m{text}\x1b[22m" if use else text


def _modules(
    paths: Paths, names: Sequence[str], command: str, options: Options
) -> list[str]:
    all_modules = modules.load_all(paths)
    machine = modules.distro()
    document, _ = local_toml.read(paths)
    listed = cmd_module._listed(document)
    on = modules.enabled(all_modules, machine, listed)
    chosen = names or on
    if not names and interactive(options) and not options.yes:
        available = cmd_module.available(all_modules, machine)
        here = [module for module in all_modules if module.name in available]
        width = max((len(module.name) for module in here), default=0)
        rows = [
            f"{module.name:{width}}  {_dim(options, module.label)}" for module in here
        ]
        ticked = [i for i, module in enumerate(here) if module.name in on]
        try:
            picked = _prompt.multi_select(
                "which modules does this machine use?", rows, ticked
            )
        except _prompt.PromptError as error:
            raise PathError(str(error)) from None
        chosen = [here[i].name for i in picked]
    want = modules.closure(all_modules, chosen)
    had = on if listed is not None else []
    adding = [n for n in want if n not in had]
    leaving = [n for n in had if n not in want]
    kept = [n for n in want if n in had and n not in chosen]
    if kept:
        options.log(
            "info",
            f"still needed by the selected modules: {', '.join(kept)}",
            scope="setup",
        )
    if not adding and not leaving and (listed is not None or want == on):
        options.log("info", "the modules stay as they are", scope="setup")
        return want

    # Check the entire requested addition before writing the first enabled list.
    cmd_module._validate_available(all_modules, adding, machine)
    _summary(paths, all_modules, machine, chosen, adding, leaving, options)
    if interactive(options) and not options.yes and not _confirm("go ahead?", True):
        raise PathError("setup cancelled")
    if listed is None:
        _txn(paths, "modules", command, [cmd_module.enabled_op(paths, [])], options)
    if adding:
        cmd_module._add(paths, adding, command, options, initial=had.copy())
    if leaving:
        cmd_module._rm(paths, leaving, command, options)
    return want


def _summary(
    paths: Paths,
    all_modules: list[modules.Module],
    machine: modules.Distro | None,
    chosen: Sequence[str],
    adding: list[str],
    leaving: list[str],
    options: Options,
) -> None:
    width = max(map(len, adding), default=0)
    for name in adding:
        module = modules.find(all_modules, name)
        rows = [
            ("install", cmd_module._recipe_line(recipe, machine))
            for recipe in module.install
            if machine is not None and recipe.applies(machine)
        ]
        stow = link.StowDir.modules(paths, all_modules, [name], machine)
        count = sum(len(stow.tree(pkg).files) for pkg in stow.packages())
        if count:
            rows.append(("link", f"{count} files"))
        needs = [
            n
            for n in modules.closure(all_modules, [name])
            if n != name and n not in chosen
        ]
        if needs:
            rows.append(("requires", ", ".join(needs)))
        if not rows:
            options.log(
                "info", f"{name:{width}}  nothing to install or link", scope="setup"
            )
        for i, (verb, text) in enumerate(rows):
            label = name if i == 0 else ""
            options.log("info", f"{label:{width}}  {verb:<8}  {text}", scope="setup")
    if leaving:
        options.log(
            "info", f"disabled, not uninstalled: {', '.join(leaving)}", scope="setup"
        )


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


def _run_step(
    step: str, paths: Paths, preset: str | None, command: str, options: Options
) -> None:
    match step:
        case "assets":
            if assets.fetch(paths, (), command, options):
                raise PathError("the step did not succeed")
        case "index":
            cmd_theme.write_index(paths, command, options)
        case "theme":
            name = _preset(paths, preset, options)
            cmd_theme._apply(
                paths, theme_apply.Request(name, theme_apply.OWN), command, options
            )
        case "plugins":
            plugins(paths, command, options)
        case "services":
            _services(paths, command, options)
        case "defaults":
            _defaults(paths, command, options)
        case "login-shell":
            _login_shell(paths, command, options)


def _preset(paths: Paths, preset: str | None, options: Options) -> str:
    if preset:
        return preset
    if existing := theme._local_preset(read_local(paths)):
        return existing
    directory = Path(paths.root, "presets")
    names = render.shipped_names(paths)
    if not names:
        raise PathError(f"no presets in {link.show(str(directory), paths.home)}")
    fallback = "nocturne" if "nocturne" in names else names[0]
    if interactive(options) and not options.yes:
        try:
            return names[_prompt.select("which preset?", names, names.index(fallback))]
        except _prompt.PromptError as error:
            raise PathError(str(error)) from None
    options.log(
        "warn",
        f"local.toml names no preset; applying {fallback} (othala preset use <name> changes it)",
        scope="setup",
    )
    return fallback


def _layout(paths: Paths, options: Options) -> bool:
    def warn(message: str) -> bool:
        options.log("warn", message, scope="layout")
        return False

    try:
        plasma = _proc.run(["pgrep", "-x", "plasmashell"])
        running = plasma.code == 0 and plasma.stdout.strip()
    except _proc.ProcError:
        running = False
    if not running:
        return warn("no Plasma session; run othala setup again from a Plasma session")
    for tool in ("kpackagetool6", "plasma-apply-lookandfeel"):
        if _proc.which(tool) is None:
            return warn(
                f"{tool} is missing; run othala setup again once Plasma is installed"
            )
    try:
        plasma = modules.find(modules.load_all(paths), "plasma")
        src = Path(plasma.dir, "look-and-feel/dev.othala.desktop")
        installed = Path(
            paths.home,
            ".local/share/plasma/look-and-feel/dev.othala.desktop/metadata.json",
        )
        for argv in (
            [
                "kpackagetool6",
                "-t",
                "Plasma/LookAndFeel",
                "-u" if installed.exists() else "-i",
                str(src),
            ],
            ["plasma-apply-lookandfeel", "-a", "dev.othala.desktop", "--resetLayout"],
        ):
            if options.dry_run:
                options.log("plan", _proc.display(argv), scope="layout")
            else:
                _proc.check(argv)
    except cmd_steps.STEP_ERRORS as error:
        return warn(
            f"applying dev.othala.desktop failed ({error}); run othala setup again"
        )
    return True


def plugins(paths: Paths, command: str, options: Options) -> None:
    def warn(message: str) -> None:
        options.log("warn", message, scope="plugins")

    def op(
        what: str,
        program: str,
        args: list[str],
        *,
        visible: bool = True,
        **extra: object,
    ) -> dict[str, object]:
        return {
            "op": "exec",
            "what": what,
            "argv": {"program": program, "args": args, **extra},
            "visible": visible,
            "tty": False,
        }

    ops = []
    config = Path(paths.config_home)
    init = config / "nvim/init.lua"
    if _proc.which("nvim") is None:
        warn("nvim is not installed; skipping its plugins")
    elif not init.is_file():
        warn(f"no {init} yet; run othala link, then othala sync plugins")
    else:
        ops.append(
            op(
                "restore Neovim plugins from lazy-lock.json",
                "nvim",
                ["--headless", "+Lazy! restore", "+qa"],
            )
        )
    tmux = _proc.which("tmux") is not None
    directory = config / "tmux/plugins"
    tpm = directory / "tpm"
    if not tmux:
        warn("tmux is not installed; skipping its plugins")
    elif _proc.which("git") is None:
        raise PathError("git is not installed; it is needed to fetch tpm")
    elif (tpm / ".git").is_dir():
        ops.append(
            op("update tpm", "git", ["-C", str(tpm), "pull", "--quiet", "--ff-only"])
        )
    else:
        ops.append(
            op(
                f"clone tpm into {directory}",
                "git",
                [
                    "clone",
                    "--quiet",
                    "--depth",
                    "1",
                    "https://github.com/tmux-plugins/tpm",
                    str(tpm),
                ],
            )
        )
    _txn(paths, "plugins", command, ops, options)
    if tmux:
        script = tpm / "bin/install_plugins"
        if script.is_file():
            action = op(
                "install tmux plugins",
                str(script),
                [],
                visible=False,
                env=[["TMUX_PLUGIN_MANAGER_PATH", f"{directory}/"]],
            )
            _txn(paths, "plugins", command, [action], options)
        elif options.dry_run:
            options.log(
                "info",
                "would install the tmux plugins tmux.conf declares",
                scope="plugins",
            )
        else:
            warn(f"{script} is missing; run prefix + I inside tmux instead")


def _services(paths: Paths, command: str, options: Options) -> None:
    if _proc.which("systemctl") is None:
        options.log("warn", "no systemctl; skipping user services", scope="services")
        return
    ops: list[dict[str, object]] = []
    for unit in _UNITS:
        out = _proc.run(["systemctl", "--user", "list-unit-files", "--no-legend", unit])
        if out.code == 0 and out.stdout.strip():
            ops.append({"op": "enable_unit", "unit": unit, "user": True})
        else:
            options.log(
                "warn",
                f"no user unit {unit} on this machine; skipping it",
                scope="services",
            )
    _txn(paths, "services", command, ops, options)


def _defaults(paths: Paths, command: str, options: Options) -> None:
    path = Path(paths.config_home, "mimeapps.list")
    if not path.is_relative_to(paths.home):
        raise PathError(f"{path} is outside {paths.home}")
    loc = Loc("home", str(path.relative_to(paths.home)))
    fs = TxnFs(paths)
    try:
        old = fs.read_file(loc).decode() if fs.lstat(loc) is not None else ""
    except UnicodeDecodeError as error:
        raise PathError(f"decoding UTF-8 in {fs.show(loc)}: {error}") from error
    wanted = {f"image/{kind}": "org.kde.gwenview.desktop;" for kind in _IMAGES}
    wanted.update({f"video/{kind}": "mpv.desktop;" for kind in _VIDEOS})
    section = "[Default Applications]"
    defaults = [f"{kind}={app}" for kind, app in wanted.items()]
    lines = []
    inside = found = False
    for line in old.splitlines():
        text = line.strip()
        if text.startswith("["):
            inside = text == section
        elif inside and "=" in text and text.partition("=")[0].strip() in wanted:
            continue
        lines.append(line)
        if inside and text == section:
            found = True
            lines.extend(defaults)
    if not found:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([section, *defaults])
    op: dict[str, object] = {
        "op": "write_file",
        "loc": loc.wire(),
        "mode": 0o644,
        "content": ("\n".join(lines) + "\n").encode(),
    }
    _txn(paths, "defaults", command, [op], options)


def _login_shell(paths: Paths, command: str, options: Options) -> None:
    shell = next((p for p in ("/usr/bin/zsh", "/bin/zsh") if Path(p).exists()), None)
    if shell is None:
        options.log(
            "warn", "zsh is not installed; leaving the login shell alone", scope="shell"
        )
    elif _txn_login.login_shell(paths) == shell:
        options.log("info", f"the login shell is already {shell}", scope="shell")
    elif not _txn_login.listed(shell):
        options.log(
            "warn",
            f"{shell} is not listed in /etc/shells; chsh would refuse it",
            scope="shell",
        )
    elif _proc.which("chsh") is None:
        options.log(
            "warn", "chsh is missing; set the login shell by hand", scope="shell"
        )
    else:
        try:
            _txn(paths, "shell", command, [{"op": "chsh", "shell": shell}], options)
        except cmd_steps.STEP_ERRORS as error:
            options.log(
                "warn",
                f"chsh failed ({error}); set the login shell by hand",
                scope="shell",
            )
