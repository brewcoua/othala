"""Move a machine from the Rust install's legacy clones to the managed checkout.

`python -m othala.cutover` runs from the staged checkout (install.sh does this).
Under the mutation lock it plans again from the disk, maps the plan to
transaction operations and swaps the launcher last, so that
`othala txn rollback <id>` puts the Rust layout back: the legacy clones return
from their archives and the Rust launcher from the journal's stash.

Per legacy clone: an optional carry-over `move`, then one `symlink` whose
`backup` is the no-overwrite archive path (the op renames the clone there and
links in its place). A clone that is not provably the imported one stays where
it is and is reported, and so does the other: discovery takes the managed
checkout only when both legacy paths are absent or linked, so linking one
beside a kept other would leave a config link with no clone behind it. The
launcher is swapped either way and the Python CLI reads the legacy clones; run
the installer again once the kept clone is dealt with.
"""

import argparse
import dataclasses
import logging
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, ClassVar

from . import compat
from .paths import PathError, Paths
from .selfupdate.migration import (
    MigrationError,
    MigrationPlan,
    MigrationStep,
    plan_migration,
)
from .txn import engine as txn
from .txn.fs import Loc

_LOG = logging.getLogger(__name__)
_SCOPE = "cutover"
_COMMAND = "othala cutover"


class CutoverError(PathError):
    """The cutover refused, or failed and was rolled back."""


@dataclasses.dataclass(frozen=True)
class Result:
    txn_id: str | None
    kept: tuple[MigrationStep, ...]


def launcher(paths: Paths) -> bytes:
    """The shell launcher; `.pth` in the venv puts the checkout's CLI on the path."""
    python = Path(paths.data) / "checkout/cli/.venv/bin/python"
    return (
        "#!/bin/sh\n"
        "# Installed by othala's installer. `othala txn rollback` restores the\n"
        "# previous launcher.\n"
        f'exec {shlex.quote(str(python))} -s -B -m othala "$@"\n'
    ).encode()


def _loc(paths: Paths, path: Path) -> dict[str, str]:
    for root, base in (("data", paths.data), ("home", paths.home)):
        if path.is_relative_to(base) and path != Path(base):
            return Loc(root, str(path.relative_to(base))).wire()
    raise CutoverError(f"{path} is outside the data directory and HOME")


def operations(paths: Paths, plan: MigrationPlan) -> list[dict[str, Any]]:
    ops: list[dict[str, Any]] = []
    kept = any(step.action == "keep-legacy" for step in plan.steps)
    for step in plan.steps:
        if kept or step.action != "archive-and-link":
            continue
        assert step.archive is not None
        if step.carry_over is not None:
            ops.append(
                {
                    "op": "move",
                    "from": _loc(paths, step.carry_over.source),
                    "to": _loc(paths, step.carry_over.destination),
                }
            )
        ops.append(
            {
                "op": "symlink",
                "link": _loc(paths, step.path),
                "target": str(step.target),
                "backup": _loc(paths, step.archive),
                "replace_link": False,
            }
        )
    bin_dir = Path(paths.bin_dir)
    binary = bin_dir / "othala"
    if binary.is_symlink():
        # The bash-era link: write_file replaces files only.
        ops.append({"op": "remove", "loc": _loc(paths, binary)})
    ops.append(
        {
            "op": "write_file",
            "loc": _loc(paths, binary),
            "mode": 0o755,
            "content": launcher(paths),
        }
    )
    ops.append(
        {
            "op": "symlink",
            "link": _loc(paths, bin_dir / "oth"),
            "target": "othala",
            "backup": None,
            "replace_link": True,
        }
    )
    return ops


def _run_launcher(paths: Paths, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [os.path.join(paths.bin_dir, "othala"), *argv],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        text=True,
        check=False,
    )


def check_launcher(paths: Paths) -> None:
    """Raise unless the installed launcher runs the Python CLI on the new layout."""
    for argv in (("self", "version"), ("root",)):
        done = _run_launcher(paths, *argv)
        out = done.stdout.strip()
        if done.returncode or not out:
            raise CutoverError(
                f"the new launcher failed `othala {' '.join(argv)}`: "
                f"{done.stderr.strip() or out or done.returncode}"
            )
        if argv[0] == "self" and not out.startswith("othala "):
            raise CutoverError(f"the new launcher said {out!r}")


def cutover(
    paths: Paths,
    *,
    dry_run: bool = False,
    check: Callable[[Paths], None] = check_launcher,
    import_commit: str | None = None,
) -> Result:
    extra = {} if import_commit is None else {"import_commit": import_commit}
    store = txn.JournalStore(paths.state, home=paths.home)
    try:
        with nullcontext() if dry_run else txn.lock(paths.state):
            pending = store.pending()
            if pending and not dry_run:
                first = pending[0]
                raise CutoverError(
                    f"transaction {first['id']} ({first['command']}) did not finish",
                    f"run othala txn show {first['id']}, then othala txn rollback {first['id']}",
                )
            plan = plan_migration(paths, keep_customized=True, **extra)
            # The carry-over destination is re-read by the plan above; the move
            # op refuses again at apply time if it appears in between.
            checkout = Path(plan.checkout)
            compat.require(dataclasses.replace(paths, root=str(checkout / "config")))
            kept = tuple(s for s in plan.steps if s.action == "keep-legacy")
            for step in kept:
                _LOG.warning("kept %s: %s", step.path, step.reason)
            if kept:
                _LOG.warning(
                    "left the legacy clones as they are; once the kept one is "
                    "committed, reset or moved aside, run the installer again"
                )
            summary = txn.run(
                paths,
                _SCOPE,
                _COMMAND,
                operations(paths, plan),
                dry_run=dry_run,
                locked=True,
                report=True,
            )
            if dry_run or summary.id is None:
                return Result(None, kept)
            try:
                check(paths)
            except CutoverError as error:
                txn.rollback_locked(paths, store, store.load(summary.id))
                raise CutoverError(
                    f"{error}; rolled back {summary.id}",
                    "the Rust layout is back; nothing else changed",
                ) from error
            return Result(summary.id, kept)
    except (MigrationError, compat.CompatError, txn.TxnError) as error:
        raise CutoverError(str(error), getattr(error, "hint", None)) from error


class _Say(logging.Handler):
    _NAMES: ClassVar[dict[int, str]] = {
        logging.DEBUG: "debug",
        logging.INFO: "info",
        logging.WARNING: "warn",
        logging.ERROR: "error",
    }

    def emit(self, record: logging.LogRecord) -> None:
        level = self._NAMES.get(record.levelno, "error")
        if level != "debug":
            print(f"{level}: {record.getMessage()}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m othala.cutover")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    logger = logging.getLogger("othala")
    logger.addHandler(_Say())
    logger.setLevel(logging.DEBUG)
    try:
        result = cutover(Paths.from_env(), dry_run=args.dry_run)
    except PathError as error:
        print(f"error: {error}", file=sys.stderr)
        if error.hint:
            print(f"hint: {error.hint}", file=sys.stderr)
        return 1
    if result.txn_id:
        print(
            f"info: cut over to the managed checkout (txn {result.txn_id})",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
