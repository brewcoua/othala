"""Run a user command between a pair of snapper snapshots."""

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence

from .paths import display_path

_ALLOWED_ENV = {
    "HOME",
    "PATH",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LANGUAGE",
    "TERM",
    "COLORTERM",
    "NO_COLOR",
    "TZ",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "DBUS_SESSION_BUS_ADDRESS",
    "SSH_AUTH_SOCK",
    "GNUPGHOME",
    "TMUX",
    "TMUX_TMPDIR",
    "EDITOR",
    "VISUAL",
    "SUDO_ASKPASS",
    "GIT_SSH_COMMAND",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
}


class SnapshotError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def _which(program: str) -> str | None:
    path = os.environ.get("PATH")
    found = shutil.which(program, path=path) if path is not None else None
    if found is not None and not os.path.isabs(found):
        return os.path.join(os.getcwd(), found)
    return found


def _display(argv: Sequence[str]) -> str:
    parts = []
    for arg in argv:
        text = display_path(arg)
        if not re.fullmatch(r"[A-Za-z0-9\-_./=:,+@%^]+", text):
            text = "'" + text.replace("'", r"'\''") + "'"
        parts.append(text)
    return " ".join(parts)


def run(argv: list[str], *, dry_run: bool, log: Callable[[str, str], None]) -> int:
    if not argv:
        raise SnapshotError(
            "othala snapshot needs a command: othala snapshot make install"
        )
    if _which("snapper") is None:
        raise SnapshotError(
            "snapper is not installed", "install it with othala sync pkg"
        )
    try:
        os.fsencode(argv[0]).decode("utf-8")
    except UnicodeDecodeError:
        raise SnapshotError("the command's name is not UTF-8") from None

    config = os.environ.get("OTHALA_SNAPPER_CONFIG") or "root"
    if display_path(config) != config:
        config = "root"
    desc = display_path(" ".join(argv))[:72]

    def create(pre: str | None, *, plan: bool = False) -> str | None:
        args = [
            "--config",
            config,
            "create",
            "--type",
            "pre" if pre is None else "post",
            "--cleanup-algorithm",
            "number",
        ]
        if pre is not None:
            args.extend(("--pre-number", pre))
        args.extend(("--print-number", "--description", desc))
        display = _display(["sudo", "snapper", *args])
        if plan:
            log("info", f"would run: {display}")
            return None

        snapper = _which("snapper")
        if snapper is None:
            return None
        command = [snapper, *args]
        if os.getuid() != 0:
            sudo = _which("sudo")
            if sudo is None:
                return None
            command[:0] = [sudo, "--"]
        env = {
            name: value
            for name, value in os.environ.items()
            if name in _ALLOWED_ENV or name.startswith(("LC_", "XDG_", "OTHALA_"))
        }
        log("debug", f"run: {display}")
        try:
            with subprocess.Popen(
                command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            ) as process:
                assert process.stdout is not None
                stdout = process.stdout.read(1 << 20)
                # Drain past the cap so snapper can exit even with excess output.
                while process.stdout.read(1 << 16):
                    pass
                if process.wait() == 0:
                    return stdout.decode("utf-8", errors="replace").strip()
        except OSError:
            pass
        return None

    display = _display(argv)
    if dry_run:
        create(None, plan=True)
        log("info", f"would run: {display}")
        create("<pre>", plan=True)
        return 0

    pre = create(None)
    if pre is None:
        raise SnapshotError(
            f"snapper could not create the pre snapshot; snapper -c {config} list"
        )
    if not pre:
        raise SnapshotError("snapper created the pre snapshot but printed no number")
    log("info", f"pre snapshot {pre}: {desc}")

    program = argv[0]
    status = 127
    try:
        if "/" in program:
            executable = (
                program
                if os.path.isabs(program)
                else os.path.join(os.getcwd(), program)
            )
        else:
            executable = _which(program)
        if executable is None:
            log("error", f"{program} is not installed (not found on PATH)")
        else:
            log("debug", f"run: {display}")
            code = subprocess.run([executable, *argv[1:]], check=False).returncode
            status = 128 - code if code < 0 else code
    except OSError as error:
        log("error", f"starting {display}: {error.strerror} (os error {error.errno})")

    post = create(pre)
    if post is None:
        log("warn", f"the post snapshot failed; check snapper -c {config} list")
    elif not post:
        log("info", f"post snapshot taken; snapper -c {config} list")
    else:
        log("info", f"post snapshot {post}; snapper -c {config} status {pre}..{post}")
    if status:
        log(
            "warn",
            f"the command exited {status}; the pair above is what changed before it did",
        )
    return status
