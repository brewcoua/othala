"""Run the CLI inside the test process: `run(args, env=..., cwd=...)` is `python -m othala` without the spawn.

The call behaves like the process it replaces: the environment is exactly `env`
(nothing of the test process's own), the working directory is `cwd`, stdin is
`input` or empty and not a terminal, and what is written to fd 1 and fd 2, by
Python or by a program the command starts, is captured. Everything is put back
afterwards, so a call leaks no environment, directory or stream into the test
that follows. The environment passes the same checks `_guard` makes for a real
process, so a call cannot reach the real home or a real package manager.

Two things are kept between calls, because a process would pay for them once
and a test run pays for them in every call: the argument parser (one per value
of `OTHALA_PRESET`, the one thing it reads from the environment) and the compiled
code of a Jinja template (one per source and environment settings).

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
import jinja2

from othala import paths
from othala.cli import main as cli

_ENV_SETTINGS = (
    "block_start_string",
    "block_end_string",
    "variable_start_string",
    "variable_end_string",
    "comment_start_string",
    "comment_end_string",
    "line_statement_prefix",
    "line_comment_prefix",
    "trim_blocks",
    "lstrip_blocks",
    "newline_sequence",
    "keep_trailing_newline",
    "optimized",
    "undefined",
    "finalize",
    "autoescape",
)


def _cache_templates() -> None:
    compile_ = jinja2.Environment.compile
    compiled: dict[tuple, object] = {}

    def compile_cached(
        self, source, name=None, filename=None, raw=False, defer_init=False
    ):  # type: ignore[no-untyped-def]
        if raw or not isinstance(source, str):
            return compile_(self, source, name, filename, raw, defer_init)
        key = (
            type(self),
            source,
            name,
            filename,
            defer_init,
            *(id(getattr(self, setting)) for setting in _ENV_SETTINGS),
            tuple(sorted((k, id(v)) for k, v in self.filters.items())),
            tuple(sorted((k, id(v)) for k, v in self.tests.items())),
            tuple(sorted(self.globals)),
        )
        if key not in compiled:
            compiled[key] = compile_(self, source, name, filename, raw, defer_init)
        return compiled[key]

    jinja2.Environment.compile = compile_cached  # type: ignore[method-assign,assignment]


def _cache_parser() -> None:
    parser = cli._parser
    parsers: dict[str | None, object] = {}

    def parser_cached():  # type: ignore[no-untyped-def]
        preset = os.environ.get("OTHALA_PRESET")
        if preset not in parsers:
            parsers[preset] = parser()
        return parsers[preset]

    setattr(cli, "_parser", parser_cached)  # noqa: B010


_cache_templates()
_cache_parser()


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
    source: str | os.PathLike[str] | None = None,
    main: Callable[[Sequence[str]], int] | None = None,
) -> subprocess.CompletedProcess[Any]:
    """The completed process, with str output or, for `text=False`, bytes.

    `main` stands in for `cli.main`, for a test that must also change a module's clock.
    `source` is where the package claims to have been loaded from (`paths` looks for
    a developer checkout around it): a directory without a `cli` parent, as when
    the CLI runs from a copy that is not in a checkout.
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
                patch.object(paths, "__file__", str(source or paths.__file__)),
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
