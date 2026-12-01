"""Run the CLI inside the test process: `run(args, env=..., cwd=...)` is `python -m othala` without the spawn.

The call behaves like the process it replaces: the environment is exactly `env`
(nothing of the test process's own), the working directory is `cwd`, stdin is
`input` or empty and not a terminal, and what is written to fd 1 and fd 2, by
Python or by a program the command starts, is captured. Everything is put back
afterwards, so a call leaks no environment, directory or stream into the test
that follows. The environment passes the same checks `_guard` makes for a real
process, so a call cannot reach the real home or a real package manager.

Keep a real process (`python -m othala`) where the boundary is the point: the
`-m` entry, concurrency and locks, crashes, pseudo-terminals.
"""

import io
import os
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from unittest.mock import patch

import _guard

from othala import cli


def _stream(file) -> io.TextIOWrapper:
    """Unbuffered writes on a dup of `file`, which shares its offset with fds 1 and 2: a child's output lands in order."""
    return io.TextIOWrapper(
        io.FileIO(os.dup(file.fileno()), "w"),
        encoding="utf-8",
        errors="surrogateescape",
        write_through=True,
        line_buffering=False,
    )


def run(
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: str | os.PathLike[str],
    input: str | None = None,
    text: bool = True,
    main: Callable[[Sequence[str]], int] | None = None,
) -> subprocess.CompletedProcess[Any]:
    """The completed process, with str output or, for `text=False`, bytes.

    `main` stands in for `cli.main`, for a test that must also change a module's clock.
    """
    argv = ["python", "-m", "othala", *args]
    _guard.check_env(argv, env)
    entry = main or cli.main
    stdin = io.TextIOWrapper(io.BytesIO((input or "").encode()), encoding="utf-8")
    code = 0
    with (
        tempfile.TemporaryFile() as out_file,
        tempfile.TemporaryFile() as err_file,
        open(os.devnull, "rb") as devnull,
    ):
        out, err = _stream(out_file), _stream(err_file)
        saved = [os.dup(fd) for fd in (0, 1, 2)]
        previous_cwd = os.getcwd()
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(devnull.fileno(), 0)
            os.dup2(out_file.fileno(), 1)
            os.dup2(err_file.fileno(), 2)
            os.chdir(cwd)
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(sys, "stdin", stdin),
                patch.object(sys, "stdout", out),
                patch.object(sys, "stderr", err),
            ):
                try:
                    code = entry(list(args))
                except SystemExit as stop:
                    code = _exit_code(stop, err)
                except KeyboardInterrupt:
                    code = 130
                except Exception:  # noqa: BLE001  (a crash is an exit code and a traceback, as in a process)
                    traceback.print_exc(file=err)
                    code = 1
        finally:
            out.close()
            err.close()
            os.chdir(previous_cwd)
            for fd, keep in zip((0, 1, 2), saved, strict=True):
                os.dup2(keep, fd)
                os.close(keep)
        out_file.seek(0)
        err_file.seek(0)
        stdout, stderr = out_file.read(), err_file.read()
        if text:
            stdout, stderr = (
                stdout.decode(errors="replace"),
                stderr.decode(errors="replace"),
            )
    return subprocess.CompletedProcess(argv, code, stdout, stderr)


def _exit_code(stop: SystemExit, err: io.TextIOWrapper) -> int:
    if stop.code is None:
        return 0
    if isinstance(stop.code, int):
        return stop.code
    print(stop.code, file=err)
    return 1
