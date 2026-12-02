"""Progress and logs for bootstrap, setup and update."""

import json
import os
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import TextIO

from .. import __version__
from ..commands.txn import Options
from ..link import plan as link
from ..modules import catalog as modules
from ..paths import PathError, Paths
from ..txn.engine import TxnError
from ..txn.fs import Loc, TxnFs

STEP_ERRORS = (OSError, PathError, TxnError, modules.ModuleError, link.LinkError)
LOG: ContextVar[TextIO | None] = ContextVar("step_log", default=None)
_KEEP_LOGS = 10


def tee(scope: str, line: str) -> None:
    if (file := LOG.get()) is not None:
        with suppress(OSError):
            print(f"{datetime.now():%H:%M:%S} {scope or '-':<10} {line}", file=file)


@contextmanager
def open_log(
    paths: Paths, name: str, options: Options
) -> Generator[Path | None, None, None]:
    if options.dry_run:
        yield None
        return
    fs = TxnFs(paths)
    directory = Loc("state", "logs")
    prefix = f"{name}-"
    names = fs.listdir(directory) if fs.lstat(directory) is not None else []
    old = sorted(
        (name for name in names if name.startswith(prefix) and name.endswith(".log")),
        key=lambda name: name.removesuffix(".log"),
    )
    for file in old[: max(0, len(old) + 1 - _KEEP_LOGS)]:
        fs.unlink(Loc("state", f"logs/{file}"))
    stem = f"{prefix}{datetime.now():%Y%m%d-%H%M%S-%f}"
    suffix = ""
    while True:
        loc = Loc("state", f"logs/{stem}{suffix}.log")
        with fs._parent(loc, create=0o700) as (parent, file):
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                fd = os.open(file, flags, 0o600, dir_fd=parent)
            except FileExistsError:
                suffix = f"-{int(suffix[1:] or '0') + 1:03}"
                continue
        break
    with os.fdopen(fd, "w", encoding="utf-8", buffering=1) as file:
        token = LOG.set(file)
        try:
            yield Path(fs.abs(loc))
        finally:
            LOG.reset(token)


class Steps:
    def __init__(self, name: str, options: Options, total: int, log: Path | None):
        self.name = name
        self.options = options
        self.total = total
        self.log = log
        self.number = 0

    def next(self, name: str) -> None:
        self.number += 1
        self.options.log(
            "info", f"[{self.number}/{self.total}] {name}", scope=self.name
        )

    def must[T](self, resume: str, call: Callable[[], T]) -> T:
        try:
            return call()
        except STEP_ERRORS as error:
            if self.log is not None:
                self.options.log(
                    "info", f"the full log is in {self.log}", scope=self.name
                )
            raise TxnError(
                str(error), getattr(error, "hint", None) or resume
            ) from error


def selected(
    paths: Paths,
    name: str,
    order: Sequence[str],
    start: str | None,
    only: str | None,
    options: Options,
    *,
    obsolete: Sequence[str] = (),
) -> tuple[list[str], list[str]]:
    fs = TxnFs(paths)
    loc = Loc("state", f"{name}.json")
    version, done = "", []
    if fs.lstat(loc) is not None:
        data = fs.read_file(loc, (64 << 10) + 1)
        if len(data) > 64 << 10:
            raise TxnError(f"{fs.show(loc)} is larger than {64 << 10} bytes")
        try:
            value = json.loads(data)
            if not isinstance(value, dict):
                raise TypeError("expected an object")
            version, done = value.get("version", ""), value.get("done")
            if (
                not isinstance(version, str)
                or not isinstance(done, list)
                or any(step not in order and step not in obsolete for step in done)
            ):
                raise ValueError("invalid version or completed steps")
            done = [step for step in done if step in order]
        except (TypeError, ValueError, RecursionError) as error:
            version, done = "", []
            options.log("warn", f"ignoring {fs.show(loc)}: {error}", scope=name)
    if only is not None:
        return [only], done
    if start is not None:
        return list(order[order.index(start) :]), done
    if done and version != __version__:
        who = version or "an older othala"
        options.log(
            "info",
            f"{who} recorded the last {name}, this is {__version__}; running every step again",
            scope=name,
        )
        done = []
    start = next((step for step in order if step not in done), order[0])
    todo = list(order[order.index(start) :])
    if len(todo) < len(order):
        options.log("info", f"resuming the last {name} at {start}", scope=name)
    return todo, done


def record(paths: Paths, name: str, done: list[str], options: Options) -> None:
    if not options.dry_run:
        data = json.dumps({"version": __version__, "done": done}, indent=2).encode()
        TxnFs(paths).write_file(
            Loc("state", f"{name}.json"), data, 0o600, parents_mode=0o700
        )
