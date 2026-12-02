"""Log lines on stderr: `mark: message`, or a coloured glyph and a highlighted message."""

import logging
import os
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from datetime import datetime
from typing import TextIO

from .caps import Caps
from .highlight import highlight
from .style import DIM, RESET, glyph

Log = Callable[..., None]

# The log file of a running bootstrap, setup or update; every line is copied there.
STEP_LOG: ContextVar[TextIO | None] = ContextVar("step_log", default=None)

_LEVELS = {"off": 0, "error": 1, "warn": 2, "info": 3, "debug": 4, "trace": 5}
# Marks that are more than a level: a hint and a plan are info, a revert warns.
_MARK_LEVELS = {
    "hint": "info",
    "plan": "info",
    "reverted": "warn",
    "skip": "debug",
    "ok": "info",
    "irreversible": "info",
    "unverified": "warn",
    "failed": "error",
    "blocked": "error",
    "revert-failed": "error",
}
_PLAIN_MARKS = {
    "reverted": "info",
    "irreversible": "ok",
    "unverified": "warn",
    "failed": "error",
    "blocked": "error",
    "revert-failed": "error",
}
_RECORD_LEVELS = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warn",
    logging.ERROR: "error",
}


def tee(scope: str, line: str) -> None:
    if (file := STEP_LOG.get()) is not None:
        with suppress(OSError):
            print(f"{datetime.now():%H:%M:%S} {scope or '-':<10} {line}", file=file)


def log(
    mark: str,
    message: str,
    *,
    color: str,
    quiet: bool = False,
    verbose: int = 0,
    scope: str = "",
) -> None:
    default_level = 2 if quiet else 3 + min(verbose, 2)
    if _LEVELS[_MARK_LEVELS.get(mark, mark)] > _LEVELS.get(
        os.environ.get("OTHALA_LOG", "").lower(), default_level
    ):
        return
    plain = f"{_PLAIN_MARKS.get(mark, mark)}: {message}"
    tee(scope, plain)
    caps = Caps.detect(color)
    if not caps.color:
        print(plain, file=sys.stderr)
        return
    scope_label = f"{DIM}{scope:<10}{RESET}" if scope else ""
    message = highlight(message, os.environ.get("HOME", ""))
    print(f"{glyph(caps, mark)} {scope_label}{message}", file=sys.stderr)


def fail(message: str, hint: str | None, color: str, *, quiet: bool = False) -> int:
    log("error", message, color=color, quiet=quiet)
    if hint:
        log("hint", hint, color=color, quiet=quiet)
    return 1


class _Forward(logging.Handler):
    def __init__(self, log: Log):
        super().__init__()
        self._log = log

    def emit(self, record: logging.LogRecord) -> None:
        level = _RECORD_LEVELS.get(
            record.levelno, "error" if record.levelno > 40 else "info"
        )
        self._log(
            getattr(record, "txn_mark", level),
            record.getMessage(),
            scope=getattr(record, "txn_scope", "txn"),
        )


@contextmanager
def forward_logs(log: Log) -> Generator[None, None, None]:
    """Print what the `othala` loggers record as log lines."""
    logger = logging.getLogger("othala")
    handler = _Forward(log)
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
