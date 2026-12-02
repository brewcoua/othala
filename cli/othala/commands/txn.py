"""The txn and heal commands: list, show and undo what othala changed."""

import json
from collections.abc import Mapping
from contextlib import nullcontext

from ..context import Options, confirm, interactive
from ..paths import Paths
from ..txn.engine import (
    Journal,
    JournalStore,
    TxnError,
    lock,
    rollback_locked,
    rollback_plan,
)
from ..ui.caps import Caps
from ..ui.style import dim, glyph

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
    caps = Caps.detect(color).stdout()
    lines = []
    for journal in journals:
        changes = sum(entry["status"] != "skipped" for entry in journal["entries"])
        lines.append(
            f"{glyph(caps, _TXN_MARKS[journal['status']])} {journal['id']}  "
            f"{journal['status']:<13} {journal['scope']:<8} "
            f"{dim(caps, f'{changes} change(s)')}  {journal['command']}\n"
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
    caps = Caps.detect(color).stdout()
    lines = [
        f"{journal['id']}  {journal['status']}  {journal['command']}\n",
        dim(caps, f"started {journal['started']}") + "\n",
    ]
    for entry in journal["entries"]:
        line = f"{glyph(caps, _OP_MARKS[entry['status']])} {entry['what']}"
        if "note" in entry:
            line += f" ({entry['note']})"
        if "error" in entry:
            line += dim(caps, f" — {entry['error']}")
        lines.append(line + "\n")
    return "".join(lines)


def _confirm_undo(journal: Journal, options: Options) -> bool:
    """Undoing a committed transaction cannot itself be taken back."""
    if options.yes:
        return True
    question = f"undo {journal['id']} ({journal['command']})"
    if not interactive(options):
        raise TxnError(
            f"{question} needs confirmation", "pass --yes to confirm without a prompt"
        )
    return confirm(question, False)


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
