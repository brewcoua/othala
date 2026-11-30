"""Command bodies for rendering and previewing theme changes."""

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from ._theme_files import ThemeError
from ._txn_fs import TxnFs
from .paths import Paths, display_path
from .render import Hook, find, render
from .resolve import read_state
from .theme import _check_name
from .theme_apply import plan_preset_use

# Description, executable, and (where applicable) the process to look for.
_RELOAD = {
    "tmux": ("reload tmux servers", "tmux", None),
    "nvim": ("reload Neovim instances", "nvim", None),
    "gsettings": ("set the GNOME interface settings", "gsettings", None),
    "bat-cache": ("rebuild bat's theme cache", "bat", None),
    "makoctl": ("reload mako", "makoctl", "mako"),
    "kwin-reconfigure": ("reconfigure KWin", "qdbus6", "kwin_wayland"),
    "plasma-colorscheme": (
        "apply the Plasma colour scheme",
        "plasma-apply-colorscheme",
        "plasmashell",
    ),
    "plasma-wallpaper": (
        "set the Plasma wallpaper",
        "plasma-apply-wallpaperimage",
        "plasmashell",
    ),
}


def emit_stdout(paths: Paths, app: str) -> bytes:
    """Return the active theme's output for one emitter without writing it."""
    try:
        _check_name(app, "emitter")
    except ValueError as error:
        raise ThemeError(str(error)) from error

    state = read_state(paths, strict=True)
    if state is None:
        raise ThemeError(
            "no preset is active, so there is nothing to render",
            "run othala preset use <name>",
        )

    rendered = render(paths, find(paths, app), state)
    if len(rendered.files) < 2:
        return b"".join(written.content for written in rendered.files)
    return b"\n".join(
        f"==> {display_path(written.path)} <==\n".encode() + written.content
        for written in rendered.files
    )


def _running(process: str) -> bool:
    exe = shutil.which("pgrep", path=os.environ.get("PATH", ""))
    if exe is None:
        return False
    try:
        result = subprocess.run(
            [os.path.abspath(exe), "-x", process],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _sockets(directory: Path, prefix: str, *, exact: bool = False) -> bool:
    try:
        return any(
            (p.name == prefix if exact else p.name.startswith(prefix)) and p.is_socket()
            for p in directory.iterdir()
        )
    except OSError:
        return False


def _reload_status(paths: Paths, hook: Hook) -> tuple[str, bool]:
    if hook.kind == "signal":
        process = hook.get("process")
        return f"send SIG{hook.get('signal')} to {process}", not _running(process)

    description, executable, process = _RELOAD[hook.kind]
    if shutil.which(executable, path=os.environ.get("PATH", "")) is None:
        return description, True
    if process is not None and not _running(process):
        return description, True
    session = paths.session
    if hook.kind == "tmux":
        return description, not _sockets(
            Path(session.tmux_tmpdir, f"tmux-{session.uid}"), ""
        )
    if hook.kind == "nvim":
        if _sockets(Path(session.runtime_dir), "nvim."):
            return description, False
        try:
            listening = any(
                _sockets(p, "0", exact=True)
                for p in Path(session.tmpdir, f"nvim.{session.user}").iterdir()
            )
        except OSError:
            listening = False
        return description, not listening
    return description, hook.kind == "plasma-wallpaper" and not hook.get("path")


def dry_run_preset_use(
    paths: Paths, name: str, *, log: Callable[[str, str], None]
) -> int:
    """Describe `preset use` with Rust's marks and without any writes or reloads."""
    plan = plan_preset_use(paths, name)
    for warning in plan.warnings:
        log("warn", warning)
    fs = TxnFs(paths)
    statuses = [(f"write {fs.show(write.loc)}", done) for write, done in plan.writes]
    statuses.extend(_reload_status(paths, hook) for hook in plan.hooks)
    skipped = sum(done for _, done in statuses)
    for description, done in statuses:
        if done:
            log("skip", description)
    for description, done in statuses:
        if not done:
            log("plan", description)
    todo = len(statuses) - skipped
    if todo:
        log("info", f"theme: {todo} to change, {skipped} already done (dry run)")
    else:
        log("debug", "theme: nothing to do")
    log("info", f"would apply preset {plan.state['preset']}")
    return 0
