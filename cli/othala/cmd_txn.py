"""The txn and heal commands: list, show and undo what othala changed."""

import json
import logging
import os
import sys
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass

from .paths import Paths
from .txn import Journal, JournalStore, TxnError, lock, rollback_locked, rollback_plan

# (utf8 glyph, ascii glyph, escape) per mark, as src/ui/style.rs draws them.
_MARKS = {
    "ok": ("✓", "+", "\x1b[32m"),
    "reverted": ("↺", "<", "\x1b[33m"),
    "warn": ("!", "!", "\x1b[1m\x1b[33m"),
    "revert-failed": ("‼", "!!", "\x1b[1m\x1b[5m\x1b[31m"),
    "plan": ("◌", "o", "\x1b[2m"),
    "skip": ("·", ".", "\x1b[2m"),
    "failed": ("✗", "x", "\x1b[1m\x1b[31m"),
}
_TXN_MARKS = {
    "committed": "ok",
    "rolled-back": "reverted",
    "in-progress": "warn",
    "revert-failed": "revert-failed",
}
_OP_MARKS = {
    "pending": "plan",
    "skipped": "skip",
    "applying": "warn",
    "reverting": "warn",
    "applied": "ok",
    "failed": "failed",
    "reverted": "reverted",
    "revert-failed": "revert-failed",
}
_LEVELS = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warn",
    logging.ERROR: "error",
}

Log = Callable[..., None]
_MUTATING: ContextVar[str | None] = ContextVar("mutation_state", default=None)


@dataclass(frozen=True)
class Options:
    """The global flags a transaction command honours."""

    dry_run: bool
    yes: bool
    no_input: bool
    color: str
    log: Log


class _Forward(logging.Handler):
    def __init__(self, log: Log):
        super().__init__()
        self._log = log

    def emit(self, record: logging.LogRecord) -> None:
        level = _LEVELS.get(record.levelno, "error" if record.levelno > 40 else "info")
        self._log(
            getattr(record, "txn_mark", level),
            record.getMessage(),
            scope=getattr(record, "txn_scope", "txn"),
        )


@contextmanager
def forward_logs(log: Log) -> Generator[None, None, None]:
    """Print what the transaction code logs as `level: message` lines."""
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


def _env_flag(name: str) -> bool:
    value = os.environ.get(name)
    return bool(value) and value != "0" and value.lower() != "false"


def interactive(options: Options) -> bool:
    """Prompts appear only for a person: stdin and stderr terminals, no CI."""
    return (
        not options.no_input
        and not _env_flag("CI")
        and sys.stdin.isatty()
        and sys.stderr.isatty()
    )


def _colors(color: str) -> tuple[bool, bool]:
    """Whether stdout is coloured, and whether glyphs may be UTF-8."""
    env = os.environ
    env_color = env.get("OTHALA_COLOR")
    if color == "auto" and env_color in ("always", "never"):
        color = env_color
    forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
    terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
    use = not env.get("NO_COLOR") and (
        color == "always" or (color == "auto" and (forced or terminal))
    )
    locale = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
    return use and sys.stdout.isatty(), "utf8" in locale.lower().replace("-", "")


class _Paint:
    def __init__(self, color: str):
        self.color, self.utf8 = _colors(color)

    def glyph(self, mark: str) -> str:
        utf8, ascii_, escape = _MARKS[mark]
        text = utf8 if self.utf8 else ascii_
        return f"{escape}{text}\x1b[0m" if self.color else text

    def dim(self, text: str) -> str:
        return f"\x1b[2m{text}\x1b[0m" if self.color else text


def _counts(journal: Journal) -> tuple[int, int, int]:
    applied = skipped = failed = 0
    for entry in journal["entries"]:
        if entry["status"] == "applied":
            applied += 1
        elif entry["status"] == "skipped":
            skipped += 1
        elif "error" in entry:
            failed += 1
    return applied, skipped, failed


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def list_transactions(paths: Paths, *, as_json: bool, color: str) -> str:
    journals = JournalStore(paths.state, home=paths.home).all()
    if as_json:
        rows = []
        for journal in journals:
            ok, skipped, failed = _counts(journal)
            rows.append(
                {
                    **{
                        key: journal[key]
                        for key in ("id", "scope", "command", "started", "status")
                    },
                    "ok": ok,
                    "skipped": skipped,
                    "failed": failed,
                }
            )
        return _dump(rows)
    paint = _Paint(color)
    lines = []
    for journal in journals:
        changes = sum(entry["status"] != "skipped" for entry in journal["entries"])
        lines.append(
            f"{paint.glyph(_TXN_MARKS[journal['status']])} {journal['id']}  "
            f"{journal['status']:<13} {journal['scope']:<8} "
            f"{paint.dim(f'{changes} change(s)')}  {journal['command']}\n"
        )
    return "".join(lines)


def show_transaction(paths: Paths, txn_id: str, *, as_json: bool, color: str) -> str:
    journal = JournalStore(paths.state, home=paths.home).load(txn_id)
    if as_json:
        # Rust prints its own field order, whatever order the file was written in.
        entries = [
            {
                key: entry[key]
                for key in ("op", "what", "status", "undo", "note", "error")
                if key in entry
            }
            for entry in journal["entries"]
        ]
        ordered: Mapping[str, object] = {
            **{
                key: journal[key]
                for key in ("format", "id", "scope", "command", "started", "status")
            },
            "entries": entries,
        }
        return _dump(ordered)
    paint = _Paint(color)
    lines = [
        f"{journal['id']}  {journal['status']}  {journal['command']}\n",
        paint.dim(f"started {journal['started']}") + "\n",
    ]
    for entry in journal["entries"]:
        line = f"{paint.glyph(_OP_MARKS[entry['status']])} {entry['what']}"
        if "note" in entry:
            line += f" ({entry['note']})"
        if "error" in entry:
            line += paint.dim(f" — {entry['error']}")
        lines.append(line + "\n")
    return "".join(lines)


def _confirm(question: str, default: bool) -> bool:
    suffix = "(Y/n)" if default else "(y/N)"
    while True:
        sys.stderr.write(f"? {question} {suffix} ")
        sys.stderr.flush()
        try:
            answer = input().strip().lower()
        except EOFError:
            raise TxnError("operation was canceled by the user") from None
        except KeyboardInterrupt:
            raise TxnError("operation was interrupted by the user") from None
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False


def _confirm_undo(journal: Journal, options: Options) -> bool:
    """Undoing a committed transaction cannot itself be taken back."""
    if options.yes:
        return True
    question = f"undo {journal['id']} ({journal['command']})"
    if not interactive(options):
        raise TxnError(
            f"{question} needs confirmation", "pass --yes to confirm without a prompt"
        )
    return _confirm(question, False)


def undo(paths: Paths, txn_id: str, options: Options) -> int:
    store = JournalStore(paths.state, home=paths.home)
    with nullcontext() if options.dry_run else lock(paths.state):
        journal = store.load(txn_id)
        if journal["status"] == "committed" and not _confirm_undo(journal, options):
            return 1
        if options.dry_run:
            for what in rollback_plan(journal):
                options.log("plan", f"revert {what}")
        else:
            rollback_locked(paths, store, journal)
    return 0


def heal(paths: Paths, options: Options) -> int:
    """Roll back every unfinished transaction, oldest first, without asking."""
    store = JournalStore(paths.state, home=paths.home)
    with nullcontext() if options.dry_run else lock(paths.state):
        pending = store.pending()
        if not pending:
            options.log("info", "no unfinished transactions")
            return 0
        failed = 0
        for journal in pending:
            if options.dry_run:
                options.log("plan", f"roll back {journal['id']} ({journal['command']})")
                continue
            try:
                rollback_locked(paths, store, journal)
            except (OSError, TxnError) as error:
                options.log("error", f"{journal['id']}: {error}")
                failed += 1
    return 1 if failed else 0


def recover(paths: Paths, options: Options) -> None:
    """Before a command changes anything: offer to roll back unfinished transactions.

    Call before taking the mutation lock, inside `forward_logs`.
    """
    with mutating(paths, options):
        pass


@contextmanager
def mutating(paths: Paths, options: Options) -> Generator[None, None, None]:
    """Recover under the lock and keep it held through planning and apply."""
    if options.dry_run or _MUTATING.get() == paths.state:
        yield
        return
    store = JournalStore(paths.state, home=paths.home)
    with lock(paths.state):
        for journal in store.pending():
            txn_id = journal["id"]
            options.log(
                "warn",
                f"transaction {txn_id} ({journal['scope']}) did not finish: {journal['command']}",
            )
            question = f"roll back the unfinished transaction {txn_id}?"
            if interactive(options) and (options.yes or _confirm(question, True)):
                rollback_locked(paths, store, journal)
            else:
                raise TxnError(
                    f"transaction {txn_id} did not finish, so its changes may be half made",
                    f"run othala txn show {txn_id}, then othala txn rollback {txn_id}",
                )
        token = _MUTATING.set(paths.state)
        try:
            yield
        finally:
            _MUTATING.reset(token)
