"""Run a program the way the Rust runner does: allow-listed environment, no stdin, output captured."""

import logging
import os
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ..paths import display_path

_LOG = logging.getLogger(__name__)

ALLOWED_ENV = {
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


class ProcError(OSError):
    """A program that could not run, or that failed."""

    def __init__(self, message: str, cause: str | None = None):
        super().__init__(message)
        # What the Rust error chain adds after the message, where it prints the whole chain.
        self.cause = cause

    def chain(self) -> str:
        return f"{self}: {self.cause}" if self.cause else str(self)


@dataclass(frozen=True)
class Out:
    code: int | None
    stdout: bytes
    stderr: bytes

    def lines(self) -> list[str]:
        return self.stdout.decode(errors="replace").splitlines()


def which(program: str) -> str | None:
    path = os.environ.get("PATH")
    found = shutil.which(program, path=path) if path is not None else None
    if found is not None and not os.path.isabs(found):
        return os.path.join(os.getcwd(), found)
    return found


def display(argv: Sequence[str]) -> str:
    """The command line as a person would type it."""
    parts = []
    for arg in argv:
        text = display_path(arg)
        if not re.fullmatch(r"[A-Za-z0-9\-_./=:,+@%^]+", text):
            text = "'" + text.replace("'", r"'\''") + "'"
        parts.append(text)
    return " ".join(parts)


def run(
    argv: Sequence[str],
    *,
    privileged: bool = False,
    stdin: Literal["null", "inherit"] = "null",
    output: Literal["capture", "inherit", "null"] = "capture",
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
) -> Out:
    """Run to completion; a non-zero exit is an `Out`, not an error.

    `privileged` goes through `sudo -- <program>` with no environment carried
    over, as Rust does. `env` adds to the allow-listed environment.
    """
    program = argv[0]
    exe = which(program)
    if exe is None:
        raise ProcError(
            f"{program} is not installed (not found on PATH)",
            "cannot find binary path",
        )
    command = [exe, *argv[1:]]
    if privileged:
        sudo = which("sudo")
        if sudo is None:
            raise ProcError(
                "this needs root, and sudo is not installed",
                "cannot find binary path",
            )
        command = [sudo, "--", *command]
    child_env = {
        key: value
        for key, value in os.environ.items()
        if key in ALLOWED_ENV or key.startswith(("LC_", "XDG_", "OTHALA_"))
    }
    child_env.update(env or {})
    shown = display(["sudo", *argv] if privileged else argv)
    _LOG.debug("run: %s", shown)
    try:
        done = subprocess.run(
            command,
            env=child_env,
            cwd=cwd,
            stdin=None if stdin == "inherit" else subprocess.DEVNULL,
            stdout={"capture": subprocess.PIPE, "inherit": None}.get(
                output, subprocess.DEVNULL
            ),
            stderr={"capture": subprocess.PIPE, "inherit": None}.get(
                output, subprocess.DEVNULL
            ),
            check=False,
        )
    except OSError as error:
        raise ProcError(f"starting {shown}", str(error)) from error
    return Out(
        done.returncode if done.returncode >= 0 else None,
        done.stdout or b"",
        done.stderr or b"",
    )


def check(argv: Sequence[str], **options: Any) -> Out:
    """Run, and fail with the program's own complaint on a non-zero exit."""
    out = run(argv, **options)
    if out.code == 0:
        return out
    why = next(
        (
            line.strip()
            for line in out.stderr.decode(errors="replace").splitlines()
            if line.strip()
        ),
        "",
    )
    code = "a signal" if out.code is None else f"status {out.code}"
    shown = display(["sudo", *argv] if options.get("privileged") else argv)
    message = f"{shown} failed with {code}"
    raise ProcError(f"{message}: {why}" if why else message)
