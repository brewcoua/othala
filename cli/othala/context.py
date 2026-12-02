"""What every command that changes the machine shares: the global flags, prompts and the lock."""

import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from .paths import Paths
from .txn.engine import JournalStore, TxnError, lock, rollback_locked
from .ui import prompt as _prompt
from .ui.caps import Caps
from .ui.log import Log

_MUTATING: ContextVar[str | None] = ContextVar("mutation_state", default=None)


@dataclass(frozen=True)
class Options:
    """The global flags a transaction command honours."""

    dry_run: bool
    yes: bool
    no_input: bool
    caps: Caps
    log: Log


def env_flag(name: str) -> bool:
    value = os.environ.get(name)
    return bool(value) and value != "0" and value.lower() != "false"


def interactive(options: Options) -> bool:
    """Prompts appear only for a person: stdin and stderr terminals, no CI."""
    return (
        not options.no_input
        and not env_flag("CI")
        and sys.stdin.isatty()
        and sys.stderr.isatty()
    )


def confirm(question: str, default: bool) -> bool:
    try:
        return _prompt.confirm(question, default)
    except _prompt.PromptError as error:
        raise TxnError(str(error)) from None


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
            if interactive(options) and (options.yes or confirm(question, True)):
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
