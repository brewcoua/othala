"""Run a program the way the Rust runner does: allow-listed environment, no stdin, output captured."""

import os
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from .paths import display_path
from .snapshot import _ALLOWED_ENV, _which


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


which = _which


def display(argv: Sequence[str]) -> str:
    """The command line as a person would type it."""
    parts = []
    for arg in argv:
        text = display_path(arg)
        if not re.fullmatch(r"[A-Za-z0-9\-_./=:,+@%^]+", text):
            text = "'" + text.replace("'", r"'\''") + "'"
        parts.append(text)
    return " ".join(parts)


def run(argv: Sequence[str]) -> Out:
    """Run to completion; a non-zero exit is an `Out`, not an error."""
    program = argv[0]
    exe = _which(program)
    if exe is None:
        raise ProcError(
            f"{program} is not installed (not found on PATH)",
            "cannot find binary path",
        )
    env = {
        key: value
        for key, value in os.environ.items()
        if key in _ALLOWED_ENV or key.startswith(("LC_", "XDG_", "OTHALA_"))
    }
    try:
        done = subprocess.run(
            [exe, *argv[1:]],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise ProcError(f"starting {display(argv)}", str(error)) from error
    return Out(
        done.returncode if done.returncode >= 0 else None, done.stdout, done.stderr
    )


def check(argv: Sequence[str]) -> Out:
    """Run, and fail with the program's own complaint on a non-zero exit."""
    out = run(argv)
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
    message = f"{display(argv)} failed with {code}"
    raise ProcError(f"{message}: {why}" if why else message)
