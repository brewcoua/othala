"""Apply and recover transactions using Rust format-1 journals."""

import errno
import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import stat
import time
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast, get_args

from . import (
    _txn_assets,
    _txn_checkout,
    _txn_guard,
    _txn_pkg,
    _txn_release,
    _txn_system,
)
from ._txn_fs import (
    Loc,
    TxnFs,
    io_context,
    mkdirs,
    same_target,
    show_path,
    write_atomic,
)
from ._txn_login import BUILDERS as _LOGIN_BUILDERS
from ._txn_login import REVERTERS as _LOGIN_REVERTERS
from ._txn_op import (
    Action,
    OldLink,
    Previous,
    SavedFile,
    TxnError,
    artifact,
    capture,
    link_target,
    missing_dirs,
    path_undo,
    previous,
    restore,
    reversibility,
)
from ._txn_reload import Reload
from .paths import Paths

_LOG = logging.getLogger(__name__)
_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")
_FORMAT = 1
_KEEP = 20
_MAX_BYTES = 16 << 20
_FILE = "journal.json"
_TOUCHED = {"applying", "applied", "failed", "reverting", "revert-failed"}
_FILESYSTEM_OPS = ("write_file", "mkdir", "symlink", "remove", "move")
# Op kinds with nothing to undo (Rust's Reversibility::None, such as reloads). A
# failed apply is a warning, and rollback only marks them reverted.
_BUILDERS = {
    **_txn_checkout.BUILDERS,
    **_LOGIN_BUILDERS,
    **_txn_pkg.BUILDERS,
    **_txn_release.BUILDERS,
    **_txn_guard.BUILDERS,
    **_txn_system.BUILDERS,
    **_txn_assets.BUILDERS,
}
_REVERTERS = {
    **_txn_checkout.REVERTERS,
    **_txn_pkg.REVERTERS,
    **_LOGIN_REVERTERS,
    **_txn_release.REVERTERS,
    **_txn_guard.REVERTERS,
    **_txn_system.REVERTERS,
    **_txn_assets.REVERTERS,
}

TxnStatus = Literal["in-progress", "committed", "rolled-back", "revert-failed"]
OpStatus = Literal[
    "pending",
    "skipped",
    "applying",
    "applied",
    "failed",
    "reverting",
    "reverted",
    "revert-failed",
]


class Entry(TypedDict):
    # Only the envelope belongs here. The op ports own typed payloads and Loc validation.
    op: dict[str, Any]
    what: str
    status: OpStatus
    undo: dict[str, Any]
    note: NotRequired[str]
    error: NotRequired[str]


class Journal(TypedDict):
    format: int
    id: str
    scope: str
    command: str
    started: str
    status: TxnStatus
    entries: list[Entry]


class _Interrupts:
    """Count Ctrl-C presses while a transaction runs, as the Rust CLI does.

    The first stops apply after the current op and reverts, the second abandons
    the revert, the third exits at once. Outside a transaction Ctrl-C is untouched.
    """

    count = 0

    def __enter__(self) -> None:
        self.count = 0
        try:
            self._previous = signal.signal(signal.SIGINT, self._press)
        except ValueError:  # not the main thread
            self._installed = False
        else:
            self._installed = True

    def __exit__(self, *_: object) -> None:
        if self._installed:
            signal.signal(signal.SIGINT, self._previous)

    def _press(self, _signum: int, _frame: object) -> None:
        self.count += 1
        if self.count >= 3:
            os._exit(130)
        if self.count == 1:
            _LOG.warning(
                "interrupted: stopping after this step and putting things back "
                "(Ctrl-C again to stop that)"
            )


_interrupts = _Interrupts()


class _SaveFailed(Exception):
    """The journal could not be written, so what is on disk may be stale."""


def _save(store: "JournalStore", journal: Journal) -> None:
    try:
        store.save(journal)
    except (OSError, TxnError) as error:
        raise _SaveFailed(str(error)) from error


@dataclass(frozen=True)
class Summary:
    ok: int = 0
    skipped: int = 0
    failed: int = 0
    id: str | None = None
    plan: tuple[str, ...] = ()
    skips: tuple[str, ...] = ()


def _say(
    scope: str, mark: str, message: str, *args: object, level: int = logging.INFO
) -> None:
    """One progress line as Rust's `status!` prints it, in `scope`'s own transaction."""
    _LOG.log(level, message, *args, extra={"txn_mark": mark, "txn_scope": scope})


def counts(journal: Journal) -> tuple[int, int, int]:
    """Entries applied, skipped, and the others that carry an error."""
    applied = skipped = failed = 0
    for entry in journal["entries"]:
        if entry["status"] == "applied":
            applied += 1
        elif entry["status"] == "skipped":
            skipped += 1
        elif "error" in entry:
            failed += 1
    return applied, skipped, failed


def new_journal(scope: str, command: str, entries: list[Entry]) -> Journal:
    seconds, nanos = divmod(time.time_ns(), 1_000_000_000)
    salt = ((os.getpid() * 0x9E3779B9) ^ nanos) & 0xFFFF
    local_time = datetime.fromtimestamp(seconds)
    utc = datetime.fromtimestamp(seconds, UTC)
    fraction = f".{nanos:09d}".rstrip("0") if nanos else ""
    return {
        "format": _FORMAT,
        "id": f"{local_time:%Y%m%d-%H%M%S}-{salt:04x}",
        "scope": scope,
        "command": command,
        "started": f"{utc:%Y-%m-%dT%H:%M:%S}{fraction}Z",
        "status": "in-progress",
        "entries": entries,
    }


@contextmanager
def lock(
    state: str | os.PathLike[str], *, wait: float = 10
) -> Generator[None, None, None]:
    """Hold an exclusive flock on the shared lock file until the scope exits."""
    state = Path(state)
    path = state / "othala.lock"
    with io_context("creating", state):
        mkdirs(state, 0o700)
    with io_context("opening", path):
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        start = time.monotonic()
        told = False
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() - start >= wait:
                    raise TxnError(
                        f"another othala is still running after {int(wait)}s",
                        "wait for it to finish, or find it with: pgrep -a othala",
                    ) from None
                if not told:
                    _LOG.info("waiting for another othala to finish")
                    told = True
                time.sleep(0.1)
            except OSError:
                with io_context("locking", path):
                    raise
        yield
    finally:
        os.close(fd)


@contextmanager
def _directory(
    name: str | Path, parent: int | None = None, *, create: bool = False
) -> Generator[int, None, None]:
    if create:
        with suppress(FileExistsError):
            os.mkdir(name, 0o700, dir_fd=parent)
    # The configured state root may be a symlink; its children must stay beneath it.
    flags = os.O_RDONLY | os.O_DIRECTORY
    if parent is not None:
        flags |= os.O_NOFOLLOW
    fd = os.open(name, flags, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _invalid_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant {value}")


def _decode(data: bytes, txn_id: str, path: str) -> Journal:
    try:
        journal = json.loads(data.decode("utf-8"), parse_constant=_invalid_constant)
        # Reject lone surrogates even if a JSON escape hid them from UTF-8 decoding.
        json.dumps(journal, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError) as error:
        raise TxnError(f"reading {path}: {error}") from error
    if not isinstance(journal, dict) or type(journal.get("format")) is not int:
        raise TxnError(f"reading {path}: invalid journal format")
    if journal["format"] != _FORMAT:
        raise TxnError(
            f"{path} has journal format {journal['format']}, this othala reads {_FORMAT}"
        )
    if (
        journal.get("id") != txn_id
        or not all(
            isinstance(journal.get(key), str) for key in ("scope", "command", "started")
        )
        or journal.get("status") not in get_args(TxnStatus)
        or not isinstance(journal.get("entries"), list)
    ):
        raise TxnError(f"reading {path}: invalid journal envelope")
    for entry in journal["entries"]:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("op"), dict)
            or not isinstance(entry["op"].get("op"), str)
            or not isinstance(entry.get("what"), str)
            or entry.get("status") not in get_args(OpStatus)
        ):
            raise TxnError(f"reading {path}: invalid operation envelope")
        undo = entry.setdefault("undo", {"undo": "nothing"})
        if not isinstance(undo, dict) or not isinstance(undo.get("undo"), str):
            raise TxnError(f"reading {path}: invalid undo envelope")
        for key in ("note", "error"):
            value = entry.get(key)
            if value is None:
                entry.pop(key, None)
            elif not isinstance(value, str):
                raise TxnError(f"reading {path}: invalid operation {key}")
    return cast(Journal, journal)


class JournalStore:
    """Storage below a configured state root. Hold the mutation lock for writes."""

    def __init__(self, state: str | os.PathLike[str], *, home: str | None = None):
        self.state = Path(state)
        self.home = home

    @staticmethod
    def _check_id(txn_id: str) -> None:
        if not _ID.fullmatch(txn_id):
            quoted = json.dumps(txn_id, ensure_ascii=False)
            raise TxnError(f"{quoted} is not a transaction id", "run othala txn list")

    @staticmethod
    def _ids(txns: int) -> list[str]:
        return sorted(name for name in os.listdir(txns) if _ID.fullmatch(name))

    def _load(self, txns: int, txn_id: str) -> Journal:
        path = self.state / "txn" / txn_id / _FILE
        with io_context("opening", path), _directory(txn_id, txns) as txn:
            fd = os.open(_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=txn)
            with io_context("reading", path), os.fdopen(fd, "rb") as file:
                if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                    shown = show_path(path, self.home)
                    raise TxnError(f"reading {shown}: not a regular file")
                data = file.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise TxnError(f"{show_path(path)} is larger than {_MAX_BYTES} bytes")
        return _decode(data, txn_id, show_path(path, self.home))

    def load(self, txn_id: str) -> Journal:
        self._check_id(txn_id)
        try:
            with _directory(self.state) as state, _directory("txn", state) as txns:
                return self._load(txns, txn_id)
        except OSError as error:
            if error.errno != errno.ENOENT:
                raise
            raise TxnError(f"no transaction {txn_id}", "run othala txn list") from None

    def save(self, journal: Journal, *, new: bool = False) -> None:
        txn_id = journal["id"]
        self._check_id(txn_id)
        data = json.dumps(
            journal, ensure_ascii=False, allow_nan=False, indent=2
        ).encode("utf-8")
        if len(data) > _MAX_BYTES:
            raise TxnError(f"{_FILE} is larger than {_MAX_BYTES} bytes")
        mkdirs(self.state, 0o700)
        with (
            _directory(self.state) as state,
            _directory("txn", state, create=True) as txns,
        ):
            if new:
                try:
                    os.mkdir(txn_id, 0o700, dir_fd=txns)
                except FileExistsError:
                    raise TxnError(f"transaction {txn_id} already exists") from None
            with _directory(txn_id, txns, create=not new) as txn:
                write_atomic(txn, _FILE, data, 0o600)

    def all(self) -> list[Journal]:
        """List oldest first, reporting and skipping journals that cannot be read."""
        journals = []
        try:
            with _directory(self.state) as state, _directory("txn", state) as txns:
                for txn_id in self._ids(txns):
                    try:
                        journals.append(self._load(txns, txn_id))
                    except (OSError, TxnError) as error:
                        _LOG.warning("skipping transaction %s: %s", txn_id, error)
        except FileNotFoundError:
            pass
        except OSError as error:
            if error.errno != errno.ENOTDIR or error.filename != "txn":
                raise
        return journals

    def latest_id(self) -> str | None:
        """The largest id, which is what rollback takes for the latest transaction."""
        try:
            with _directory(self.state) as state, _directory("txn", state) as txns:
                return max(self._ids(txns), default=None)
        except FileNotFoundError:
            return None
        except OSError as error:
            if error.errno != errno.ENOTDIR or error.filename != "txn":
                raise
            return None

    def pending(self) -> list[Journal]:
        return [journal for journal in self.all() if journal["status"] == "in-progress"]

    def prune(self) -> None:
        """Keep the newest 20 slots and leave older in-progress journals alone."""
        with (
            suppress(FileNotFoundError),
            _directory(self.state) as state,
            _directory("txn", state) as txns,
        ):
            for txn_id in self._ids(txns)[:-_KEEP]:
                try:
                    if self._load(txns, txn_id)["status"] == "in-progress":
                        continue
                except (OSError, TxnError):
                    pass
                with suppress(FileNotFoundError):
                    shutil.rmtree(txn_id, dir_fd=txns)


def _restore_write(fs: TxnFs, loc: Loc, prev: Previous, made: list[Loc]) -> None:
    restore(fs, loc, prev)
    fs.remove_made(made)


def _restore_link(
    fs: TxnFs,
    link: Loc,
    target: str,
    backup: Loc | None,
    prev: Previous,
    made: list[Loc],
) -> None:
    if same_target(fs.readlink(link), target):
        fs.unlink(link)
    match prev:
        case OldLink(old):
            if fs.lstat(link) is None:
                fs.symlink(link, old)
        case "dir" | SavedFile():
            if (
                backup is not None
                and fs.lstat(backup) is not None
                and fs.lstat(link) is None
            ):
                fs.rename(backup, link)
    fs.remove_made(made)


def _restore_move(
    fs: TxnFs, source: Loc, dest: Loc, *, from_trash: bool = False
) -> None:
    if from_trash:
        if fs.lstat(source) is None or fs.lstat(dest) is not None:
            return
        fs.make_parents(dest)
    elif fs.lstat(dest) is not None or fs.lstat(source) is None:
        return
    fs.rename(source, dest)


def _reject_binary_replace(kind: object) -> None:
    if kind == "self_replace":
        raise TxnError(
            "self_replace changes a standalone Rust binary; this othala uses a managed checkout",
            "use the Rust othala for a binary rollback, or othala self update for the checkout",
        )


def _reverter(
    fs: TxnFs, txn_id: str, index: int, entry: Entry
) -> Callable[[], None] | None:
    op = entry["op"]
    undo = entry["undo"]
    kind = op["op"]
    _reject_binary_replace(kind)
    if reversibility(kind) == "none":
        return None
    if kind in _REVERTERS:
        try:
            return _REVERTERS[kind](fs, txn_id, index, op, undo)
        except (KeyError, ValueError, TypeError) as error:
            raise TxnError(
                f"{entry['what']}: invalid rollback record: {error}"
            ) from error
    if kind not in _FILESYSTEM_OPS:
        raise TxnError(
            f"transaction {txn_id}: unsupported rollback operation {kind!r}",
            f"use the Rust othala to roll back {txn_id}",
        )
    try:
        if kind == "remove":
            trash = artifact(txn_id, index, "trash")
            if undo["undo"] != "trashed" or Loc.parse(undo["trash"]) != trash:
                raise ValueError("invalid trash record")
            return partial(
                _restore_move, fs, trash, Loc.parse(op["loc"]), from_trash=True
            )

        if undo["undo"] != "path" or not isinstance(undo.get("made"), list):
            raise ValueError("expected path undo record")
        made = [Loc.parse(loc) for loc in undo["made"]]
        prev = previous(undo["prev"], artifact(txn_id, index, "stash"))
        if kind == "mkdir":
            Loc.parse(op["loc"])
            return partial(fs.remove_made, made)
        if kind == "write_file":
            return partial(_restore_write, fs, Loc.parse(op["loc"]), prev, made)
        if kind == "symlink":
            target = link_target(op["target"])
            backup = Loc.parse(op["backup"]) if op.get("backup") is not None else None
            return partial(
                _restore_link, fs, Loc.parse(op["link"]), target, backup, prev, made
            )

        source, dest = Loc.parse(op["from"]), Loc.parse(op["to"])

        def revert_move() -> None:
            _restore_move(fs, dest, source)
            fs.remove_made(made)

        return revert_move
    except (KeyError, ValueError) as error:
        raise TxnError(f"{entry['what']}: invalid rollback record: {error}") from error


def _touched(journal: Journal) -> list[tuple[int, Entry]]:
    return [
        (index, entry)
        for index, entry in reversed(list(enumerate(journal["entries"])))
        if entry["status"] in _TOUCHED
    ]


def _revert_all(fs: TxnFs, store: JournalStore, journal: Journal) -> list[str]:
    # Validate all touched entries before changing any files or journal statuses.
    steps = [
        (entry, _reverter(fs, journal["id"], index, entry))
        for index, entry in _touched(journal)
    ]
    first_error = None
    for entry, revert in steps:
        if _interrupts.count >= 2:
            store.save(journal)
            raise TxnError(
                "revert abandoned (second Ctrl-C)",
                f"run othala txn rollback {journal['id']} to finish putting things back",
            )
        if revert is None:
            entry["status"] = "reverted"
            continue
        entry["status"] = "reverting"
        store.save(journal)
        try:
            revert()
        except (OSError, TxnError) as error:
            _LOG.error("%s: revert failed: %s", entry["what"], error)
            entry["status"] = "revert-failed"
            entry["error"] = str(error)
            if first_error is None:
                first_error = error
        else:
            if reversibility(entry["op"]["op"]) == "snapshot":
                _LOG.warning(
                    "%s: not undone by othala; use the snapper pre/post pair",
                    entry["what"],
                )
            else:
                _LOG.info("reverted: %s", entry["what"], extra={"txn_mark": "reverted"})
            entry["status"] = "reverted"
        store.save(journal)
    journal["status"] = "revert-failed" if first_error else "rolled-back"
    store.save(journal)
    if first_error is not None:
        raise first_error
    return [entry["what"] for entry, _ in steps]


def rollback_plan(journal: Journal) -> list[str]:
    touched = _touched(journal)
    for _, entry in touched:
        _reject_binary_replace(entry["op"]["op"])
    return [entry["what"] for _, entry in touched]


def rollback_locked(paths: Paths, store: JournalStore, journal: Journal) -> list[str]:
    """Reverse a loaded journal while the caller holds the mutation lock."""
    txn_id = journal["id"]
    if journal["status"] == "rolled-back":
        _LOG.info("transaction %s is already rolled back", txn_id)
        return []
    if journal["status"] == "committed":
        latest = max(
            (j["id"] for j in store.all() if j["status"] != "rolled-back"),
            default=None,
        )
        if latest != txn_id:
            raise TxnError(
                f"transaction {txn_id} is not the latest; later changes build on it",
                "roll back the newer ones first (othala txn list)",
            )

    _LOG.info("rolling back %s (%s: %s)", txn_id, journal["scope"], journal["command"])
    with _interrupts:
        steps = _revert_all(TxnFs(paths), store, journal)
    _LOG.info("rolled back %s", txn_id)
    return steps


def rollback(paths: Paths, txn_id: str, *, dry_run: bool = False) -> list[str]:
    """Reverse filesystem entries in one journal and return their descriptions.

    Execution takes the mutation lock and refuses any unsupported touched entry.
    A dry run only lists touched entries in rollback order, without taking the lock.
    """
    store = JournalStore(paths.state, home=paths.home)
    if dry_run:
        return rollback_plan(store.load(txn_id))

    with lock(paths.state):
        return rollback_locked(paths, store, store.load(txn_id))


def _write_action(fs: TxnFs, loc: Loc, content: bytes, mode: int) -> Action:
    shown = fs.show(loc)
    digest = hashlib.sha256(content).hexdigest()

    def already_done() -> bool:
        missing_dirs(fs, loc)
        meta = fs.lstat(loc)
        if meta is not None and stat.S_ISDIR(meta.st_mode):
            raise TxnError(f"{shown} is a directory")
        return (
            meta is not None
            and stat.S_ISREG(meta.st_mode)
            and stat.S_IMODE(meta.st_mode) == mode
            and fs.sha256(loc) == digest
        )

    def prepare(txn_id: str, index: int) -> dict[str, Any]:
        prev = capture(fs, loc, artifact(txn_id, index, "stash"))
        return path_undo(missing_dirs(fs, loc), prev)

    def verify() -> None:
        meta = fs.lstat(loc)
        if meta is None:
            raise TxnError(f"{shown} is missing")
        if not stat.S_ISREG(meta.st_mode) or stat.S_IMODE(meta.st_mode) != mode:
            raise TxnError(f"{shown} is not a file with mode {mode:o}")
        if fs.sha256(loc) != digest:
            raise TxnError(f"{shown} does not hold what was written")

    return Action(
        {"op": "write_file", "loc": loc.wire(), "sha256": digest, "mode": mode},
        lambda: f"write {shown}",
        already_done,
        prepare,
        lambda _: fs.write_file(loc, content, mode),
        verify,
    )


def _mkdir_action(fs: TxnFs, loc: Loc, mode: int) -> Action:
    shown = fs.show(loc)

    def already_done() -> bool:
        missing_dirs(fs, loc)
        meta = fs.lstat(loc)
        if meta is None:
            return False
        if not stat.S_ISDIR(meta.st_mode):
            raise TxnError(f"{shown} exists and is not a directory")
        return True

    def prepare(_txn_id: str, _index: int) -> dict[str, Any]:
        made = missing_dirs(fs, loc)
        if fs.lstat(loc) is None:
            made.append(loc)
        return path_undo(made)

    def verify() -> None:
        meta = fs.lstat(loc)
        if meta is None or not stat.S_ISDIR(meta.st_mode):
            raise TxnError(f"{shown} is not a directory")

    return Action(
        {"op": "mkdir", "loc": loc.wire(), "mode": mode},
        lambda: f"create {shown}/",
        already_done,
        prepare,
        lambda _: fs.mkdir(loc, mode),
        verify,
    )


def _symlink_action(
    fs: TxnFs, link: Loc, target: str, backup: Loc | None, replace_link: bool
) -> Action:
    shown = fs.show(link)

    def describe() -> str:
        what = f"link {shown} → {target}"
        with suppress(OSError):
            if backup is not None and fs.lstat(link) is not None:
                return f"{what} (backing up to {fs.show(backup)})"
        return what

    def already_done() -> bool:
        missing_dirs(fs, link)
        if same_target(fs.readlink(link), target):
            return True
        meta = fs.lstat(link)
        if (
            meta is None
            or backup is not None
            or (replace_link and stat.S_ISLNK(meta.st_mode))
        ):
            return False
        raise TxnError(f"{shown} exists and is not ours")

    def prepare(_txn_id: str, _index: int) -> dict[str, Any]:
        made = missing_dirs(fs, link)
        meta = fs.lstat(link)
        if meta is None:
            return path_undo(made)
        is_link = stat.S_ISLNK(meta.st_mode)
        prev = (
            {"was": "link", "target": link_target(fs.readlink(link))}
            if is_link
            else {"was": "dir"}
        )
        if backup is not None and not (is_link and replace_link):
            made = missing_dirs(fs, backup) + made
        return path_undo(made, prev)

    def apply(_: dict[str, Any]) -> None:
        fs.make_parents(link)
        meta = fs.lstat(link)
        if meta is not None:
            if replace_link and stat.S_ISLNK(meta.st_mode):
                fs.symlink(link, target, replace=True)
                return
            if backup is None:
                raise TxnError(f"{shown} is in the way")
            if fs.lstat(backup) is not None:
                raise TxnError(f"the backup {fs.show(backup)} already exists")
            fs.make_parents(backup, 0o700)
            fs.rename(link, backup)
        fs.symlink(link, target)

    def verify() -> None:
        if not same_target(fs.readlink(link), target):
            raise TxnError(f"{shown} does not point at {target}")

    return Action(
        {
            "op": "symlink",
            "link": link.wire(),
            "target": target,
            "backup": backup.wire() if backup is not None else None,
            "replace_link": replace_link,
        },
        describe,
        already_done,
        prepare,
        apply,
        verify,
    )


def _remove_action(fs: TxnFs, loc: Loc, stop: Loc | None) -> Action:
    shown = fs.show(loc)

    def already_done() -> bool:
        meta = fs.lstat(loc)
        if meta is not None and stat.S_ISDIR(meta.st_mode):
            raise TxnError(f"{shown} is a directory")
        return meta is None

    def prepare(txn_id: str, index: int) -> dict[str, Any]:
        return {"undo": "trashed", "trash": artifact(txn_id, index, "trash").wire()}

    def apply(undo: dict[str, Any]) -> None:
        trash = Loc.parse(undo["trash"])
        fs.make_parents(trash, 0o700)
        fs.rename(loc, trash)
        if stop is None or stop.root != loc.root:
            return
        parent = loc.parent()
        while parent is not None and (
            not stop.rel or parent.rel.startswith(f"{stop.rel}/")
        ):
            if not fs.remove_empty_dir(parent):
                break
            parent = parent.parent()

    def verify() -> None:
        if fs.lstat(loc) is not None:
            raise TxnError(f"{shown} is still there")

    return Action(
        {
            "op": "remove",
            "loc": loc.wire(),
            "prune_up_to": stop.wire() if stop else None,
        },
        lambda: f"remove {shown}",
        already_done,
        prepare,
        apply,
        verify,
    )


def _move_action(fs: TxnFs, source: Loc, dest: Loc) -> Action:
    shown = fs.show(source)
    to = fs.show(dest)

    def already_done() -> bool:
        exists = fs.lstat(source) is not None
        dest_exists = fs.lstat(dest) is not None
        if exists and dest_exists:
            raise TxnError(f"{to} already exists")
        if not exists and not dest_exists:
            raise TxnError(f"{shown} does not exist")
        return not exists

    def apply(_: dict[str, Any]) -> None:
        fs.make_parents(dest)
        fs.rename(source, dest)

    def verify() -> None:
        if fs.lstat(source) is not None or fs.lstat(dest) is None:
            raise TxnError(f"{shown} was not moved")

    return Action(
        {"op": "move", "from": source.wire(), "to": dest.wire()},
        lambda: f"move {shown} → {to}",
        already_done,
        lambda _id, _index: path_undo(missing_dirs(fs, dest)),
        apply,
        verify,
    )


def _action(fs: TxnFs, scope: str, spec: Mapping[str, object]) -> Action:
    kind = spec.get("op")
    _reject_binary_replace(kind)
    if kind != "reload" and kind not in _FILESYSTEM_OPS and kind not in _BUILDERS:
        raise TxnError(
            f"{scope}: unsupported apply operation {kind!r}; nothing was changed"
        )
    try:
        if isinstance(kind, str) and kind in _BUILDERS:
            return _BUILDERS[kind](fs, spec)
        if kind == "reload":
            reload = Reload(fs.paths, spec)
            return Action(
                reload.wire(),
                lambda: reload.description,
                reload.already_done,
                lambda _id, _index: {"undo": "nothing"},
                lambda _: reload.apply(),
                lambda: None,
            )
        if kind in ("write_file", "mkdir"):
            loc = Loc.parse(spec["loc"])
            mode = spec["mode"]
            if type(mode) is not int or not 0 <= mode <= 0o7777:
                raise ValueError("expected a permission mode")
            if kind == "mkdir":
                return _mkdir_action(fs, loc, mode)
            content = spec["content"]
            if not isinstance(content, bytes):
                raise ValueError("expected file content as bytes")
            return _write_action(fs, loc, content, mode)
        if kind == "symlink":
            backup = spec.get("backup")
            replace_link = spec.get("replace_link", False)
            if not isinstance(replace_link, bool):
                raise ValueError("expected a boolean replace_link")
            return _symlink_action(
                fs,
                Loc.parse(spec["link"]),
                link_target(spec["target"]),
                Loc.parse(backup) if backup is not None else None,
                replace_link,
            )
        if kind == "remove":
            stop = spec.get("prune_up_to")
            return _remove_action(
                fs,
                Loc.parse(spec["loc"]),
                Loc.parse(stop, allow_root=True) if stop is not None else None,
            )
        return _move_action(fs, Loc.parse(spec["from"]), Loc.parse(spec["to"]))
    except (KeyError, ValueError, TypeError) as error:
        raise TxnError(
            f"{scope}: invalid {kind} operation: {error}; nothing was changed"
        ) from error


def _precheck(scope: str, actions: list[Action], report: bool) -> list[Entry]:
    entries: list[Entry] = []
    blocked = []
    for action in actions:
        what = action.describe()
        status: OpStatus = "pending"
        try:
            if action.already_done():
                status = "skipped"
                if report:
                    _say(scope, "skip", "%s", what, level=logging.DEBUG)
        except (OSError, TxnError) as error:
            blocked.append(error)
            _LOG.error("%s: %s", what, error)
        entries.append(
            {
                "op": action.wire,
                "what": what,
                "status": status,
                "undo": {"undo": "nothing"},
            }
        )
    if blocked:
        first = blocked[0]
        more = f" (and {len(blocked) - 1} more)" if len(blocked) > 1 else ""
        hint = first.hint if isinstance(first, TxnError) else None
        raise TxnError(f"{scope}: {first}{more}; nothing was changed", hint) from first
    return entries


def _apply_all(
    store: JournalStore,
    journal: Journal,
    actions: list[Action],
    report: bool = False,
) -> None:
    scope = journal["scope"]
    for index, (entry, action) in enumerate(
        zip(journal["entries"], actions, strict=True)
    ):
        if entry["status"] != "pending":
            continue
        if _interrupts.count:
            raise TxnError("interrupted")
        kind = reversibility(entry["op"]["op"])
        try:
            entry["undo"] = action.prepare(journal["id"], index)
        except (OSError, TxnError, ValueError) as error:
            entry["status"] = "reverted"
            entry["error"] = str(error)
            if report:
                _say(
                    scope, "failed", "%s: %s", entry["what"], error, level=logging.ERROR
                )
            raise TxnError(f"{entry['what']}: {error}") from error
        entry["status"] = "applying"
        _save(store, journal)
        try:
            note = action.apply(entry["undo"])
            action.verify()
        except (OSError, TxnError) as error:
            entry["error"] = str(error)
            if kind == "none":
                _say(
                    scope,
                    "unverified",
                    "%s: %s",
                    entry["what"],
                    error,
                    level=logging.WARNING,
                )
                entry["status"] = "applied"
                _save(store, journal)
                continue
            entry["status"] = "failed"
            _save(store, journal)
            if report:
                _say(
                    scope, "failed", "%s: %s", entry["what"], error, level=logging.ERROR
                )
            raise TxnError(f"{entry['what']}: {error}") from error
        entry["status"] = "applied"
        if note is not None:
            entry["note"] = note
        _save(store, journal)
        if report:
            mark = {"full": "ok", "snapshot": "irreversible", "none": "unverified"}[
                kind
            ]
            suffix = f" ({note})" if note is not None else ""
            _say(scope, mark, "%s%s", entry["what"], suffix)


def _summary_line(scope: str, found: tuple[int, int, int], txn_id: str) -> None:
    ok, skipped, failed = found
    _say(
        scope,
        "info",
        "%s: %d ok, %d skipped, %d failed (txn %s)",
        scope,
        ok,
        skipped,
        failed,
        txn_id,
    )


def run(
    paths: Paths,
    scope: str,
    command: str,
    ops: Iterable[Mapping[str, object]],
    *,
    dry_run: bool = False,
    locked: bool = False,
    report: bool = False,
) -> Summary:
    """Run a plan, using Rust op fields plus bytes `content` for writes.

    With `report`, the run prints Rust's progress itself: skipped and planned
    ops, one line per applied op, and the `N ok, M skipped, K failed` summary.
    Without it the caller prints what it wants from the returned `Summary`.

    A dry run only prechecks. A real run prechecks and applies under the mutation
    lock; unfinished journals must be recovered before it can start. Pass
    `locked=True` only if the caller already holds the lock around planning.
    """
    fs = TxnFs(paths)
    actions = [_action(fs, scope, op) for op in ops]
    if not actions:
        return Summary()
    if dry_run:
        entries = _precheck(scope, actions, report)
        plan = tuple(entry["what"] for entry in entries if entry["status"] == "pending")
        skips = tuple(
            entry["what"] for entry in entries if entry["status"] == "skipped"
        )
        if report and plan:
            for what in plan:
                _say(scope, "plan", "%s", what)
            _say(
                scope,
                "info",
                "%s: %d to change, %d already done (dry run)",
                scope,
                len(plan),
                len(skips),
            )
        elif report:
            _say(scope, "debug", "%s: nothing to do", scope, level=logging.DEBUG)
        return Summary(skipped=len(skips), plan=() if report else plan, skips=skips)

    with nullcontext() if locked else lock(paths.state):
        store = JournalStore(paths.state, home=paths.home)
        pending = store.pending()
        if pending:
            txn_id = pending[0]["id"]
            raise TxnError(
                f"transaction {txn_id} did not finish, so its changes may be half made",
                f"run othala txn show {txn_id}, then othala txn rollback {txn_id}",
            )
        entries = _precheck(scope, actions, report)
        skips = tuple(
            entry["what"] for entry in entries if entry["status"] == "skipped"
        )
        skipped = len(skips)
        if skipped == len(entries):
            if report:
                _say(scope, "debug", "%s: nothing to do", scope, level=logging.DEBUG)
            return Summary(skipped=skipped, skips=skips)

        journal = new_journal(scope, command, entries)
        # Ids order by the clock, then a salt. Two transactions in one second
        # must still sort in the order they ran, or the later one is not "the
        # latest" and cannot be rolled back first.
        latest = store.latest_id()
        if (
            latest is not None
            and journal["id"] < latest
            and journal["id"][:15] == latest[:15]
            and int(latest[16:], 16) < 0xFFFF
        ):
            journal["id"] = f"{latest[:16]}{int(latest[16:], 16) + 1:04x}"
        txn_id = journal["id"]
        hint = f"run othala txn show {txn_id} and othala txn rollback {txn_id}"
        with _interrupts:
            store.save(journal, new=True)
            try:
                _apply_all(store, journal, actions, report)
            except _SaveFailed as error:
                # Same as Rust: the journal is stale, so reverting from it would guess.
                raise TxnError(
                    f"{scope}: could not save {txn_id}, stopped without reverting: {error}",
                    hint,
                ) from error
            except (OSError, TxnError) as error:
                summary_line = counts(journal)
                try:
                    _revert_all(fs, store, journal)
                except (OSError, TxnError) as revert_error:
                    if report:
                        _summary_line(scope, summary_line, txn_id)
                    raise TxnError(
                        f"{scope} failed ({error}) and could not be fully reverted: {revert_error}",
                        hint,
                    ) from revert_error
                if report:
                    _summary_line(scope, summary_line, txn_id)
                raise TxnError(f"{scope} failed, changes reverted: {error}") from error

            journal["status"] = "committed"
            try:
                store.save(journal)
            except (OSError, TxnError) as error:
                # A failed final save might already have published the committed state.
                raise TxnError(
                    f"{scope}: could not record commit for {txn_id}: {error}", hint
                ) from error
        ok, skipped, failed = counts(journal)
        if report:
            _summary_line(scope, (ok, skipped, failed), txn_id)
        try:
            store.prune()
        except OSError as error:
            _LOG.warning("could not prune old transactions: %s", error)
        return Summary(ok=ok, skipped=skipped, failed=failed, id=txn_id, skips=skips)
