"""Format-1 transaction journals, locking, and filesystem rollback."""

import errno
import fcntl
import json
import logging
import os
import re
import shutil
import stat
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast, get_args

from ._txn_fs import Loc, RecoveryFs, mkdirs, same_target, write_atomic
from .paths import Paths

_LOG = logging.getLogger(__name__)
_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")
_FORMAT = 1
_KEEP = 20
_MAX_BYTES = 16 << 20
_FILE = "journal.json"
_TOUCHED = {"applying", "applied", "failed", "reverting", "revert-failed"}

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


class TxnError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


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
    mkdirs(state, 0o700)
    fd = os.open(state / "othala.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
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


def _decode(data: bytes, txn_id: str, path: Path) -> Journal:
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

    def __init__(self, state: str | os.PathLike[str]):
        self.state = Path(state)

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
        with _directory(txn_id, txns) as txn:
            fd = os.open(_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=txn)
            with os.fdopen(fd, "rb") as file:
                if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                    raise TxnError(f"reading {path}: not a regular file")
                data = file.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise TxnError(f"{path} is larger than {_MAX_BYTES} bytes")
        return _decode(data, txn_id, path)

    def load(self, txn_id: str) -> Journal:
        self._check_id(txn_id)
        try:
            with _directory(self.state) as state, _directory("txn", state) as txns:
                return self._load(txns, txn_id)
        except FileNotFoundError:
            raise TxnError(f"no transaction {txn_id}", "run othala txn list") from None

    def save(self, journal: Journal) -> None:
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
            _directory(txn_id, txns, create=True) as txn,
        ):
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


@dataclass(frozen=True)
class _SavedFile:
    stash: Loc
    mode: int


@dataclass(frozen=True)
class _OldLink:
    target: str


_Previous = Literal["absent", "dir"] | _SavedFile | _OldLink


def _previous(value: object, stash: Loc) -> _Previous:
    match value:
        case {"was": "absent"}:
            return "absent"
        case {"was": "dir"}:
            return "dir"
        case {"was": "link", "target": str(target)} if target and "\0" not in target:
            return _OldLink(target)
        case {"was": "file", "stash": raw, "mode": int(mode)} if (
            type(mode) is int and 0 <= mode <= 0o7777
        ):
            if Loc.parse(raw) == stash:
                return _SavedFile(stash, mode)
    raise ValueError("invalid previous path state or stash")


def _restore_write(fs: RecoveryFs, loc: Loc, prev: _Previous, made: list[Loc]) -> None:
    meta = fs.lstat(loc)
    match prev:
        case "absent":
            if meta is not None:
                if stat.S_ISDIR(meta.st_mode):
                    raise TxnError(f"{fs.show(loc)} is now a directory; leaving it")
                fs.unlink(loc)
        case "dir":
            if meta is None:
                fs.mkdir(loc)
        case _OldLink(target):
            if not same_target(fs.readlink(loc), target):
                fs.symlink(loc, target, replace=True)
        case _SavedFile(stash, mode):
            try:
                data = fs.read_file(stash)
            except FileNotFoundError:
                raise TxnError(
                    f"the saved copy of {fs.show(loc)} is gone ({fs.show(stash)})"
                ) from None
            same = (
                meta is not None
                and stat.S_ISREG(meta.st_mode)
                and stat.S_IMODE(meta.st_mode) == mode
                and meta.st_size == len(data)
                and fs.read_file(loc, len(data) + 1) == data
            )
            if not same:
                fs.write_file(loc, data, mode)
    fs.remove_made(made)


def _restore_link(
    fs: RecoveryFs,
    link: Loc,
    target: str,
    backup: Loc | None,
    prev: _Previous,
    made: list[Loc],
) -> None:
    if same_target(fs.readlink(link), target):
        fs.unlink(link)
    match prev:
        case _OldLink(old):
            if fs.lstat(link) is None:
                fs.symlink(link, old)
        case "dir" | _SavedFile():
            if (
                backup is not None
                and fs.lstat(backup) is not None
                and fs.lstat(link) is None
            ):
                fs.rename(backup, link)
    fs.remove_made(made)


def _restore_move(
    fs: RecoveryFs, source: Loc, dest: Loc, *, from_trash: bool = False
) -> None:
    if from_trash:
        if fs.lstat(source) is None or fs.lstat(dest) is not None:
            return
        fs.make_parents(dest)
    elif fs.lstat(dest) is not None or fs.lstat(source) is None:
        return
    fs.rename(source, dest)


def _reverter(
    fs: RecoveryFs, txn_id: str, index: int, entry: Entry
) -> Callable[[], None]:
    op = entry["op"]
    undo = entry["undo"]
    kind = op["op"]
    if kind not in ("write_file", "mkdir", "symlink", "remove", "move"):
        raise TxnError(
            f"transaction {txn_id}: unsupported rollback operation {kind!r}",
            f"use the Rust othala to roll back {txn_id}",
        )
    try:
        if kind == "remove":
            trash = Loc("state", f"txn/{txn_id}/trash/{index}")
            if undo["undo"] != "trashed" or Loc.parse(undo["trash"]) != trash:
                raise ValueError("invalid trash record")
            return partial(
                _restore_move, fs, trash, Loc.parse(op["loc"]), from_trash=True
            )

        if undo["undo"] != "path" or not isinstance(undo.get("made"), list):
            raise ValueError("expected path undo record")
        made = [Loc.parse(loc) for loc in undo["made"]]
        prev = _previous(undo["prev"], Loc("state", f"txn/{txn_id}/stash/{index}"))
        if kind == "mkdir":
            Loc.parse(op["loc"])
            return partial(fs.remove_made, made)
        if kind == "write_file":
            return partial(_restore_write, fs, Loc.parse(op["loc"]), prev, made)
        if kind == "symlink":
            target = op["target"]
            if not isinstance(target, str) or not target or "\0" in target:
                raise ValueError("invalid symlink target")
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


def rollback(paths: Paths, txn_id: str, *, dry_run: bool = False) -> list[str]:
    """Reverse filesystem entries in one journal and return their descriptions.

    Execution takes the mutation lock and refuses any unsupported touched entry.
    A dry run only lists touched entries in rollback order, without taking the lock.
    """
    store = JournalStore(paths.state)
    if dry_run:
        return [entry["what"] for _, entry in _touched(store.load(txn_id))]

    with lock(paths.state):
        journal = store.load(txn_id)
        if journal["status"] == "rolled-back":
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

        fs = RecoveryFs(paths)
        # Validate all touched entries before changing any files or journal statuses.
        steps = [
            (entry, _reverter(fs, txn_id, index, entry))
            for index, entry in _touched(journal)
        ]
        first_error = None
        for entry, revert in steps:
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
                entry["status"] = "reverted"
            store.save(journal)
        journal["status"] = "revert-failed" if first_error else "rolled-back"
        store.save(journal)
        if first_error is not None:
            raise first_error
        return [entry["what"] for entry, _ in steps]
