"""Format-1 transaction journals and the Rust-compatible mutation lock."""

import errno
import fcntl
import json
import logging
import os
import re
import secrets
import shutil
import stat
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast, get_args

_LOG = logging.getLogger(__name__)
_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")
_FORMAT = 1
_KEEP = 20
_MAX_BYTES = 16 << 20
_FILE = "journal.json"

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


def _make_state(state: Path) -> None:
    # Rust's recursive DirBuilder uses 0700 for intermediate directories too.
    try:
        state.mkdir(mode=0o700, exist_ok=True)
    except FileNotFoundError:
        _make_state(state.parent)
        state.mkdir(mode=0o700, exist_ok=True)


@contextmanager
def lock(
    state: str | os.PathLike[str], *, wait: float = 10
) -> Generator[None, None, None]:
    """Hold an exclusive flock on the shared lock file until the scope exits."""
    state = Path(state)
    _make_state(state)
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
        _make_state(self.state)
        with (
            _directory(self.state) as state,
            _directory("txn", state, create=True) as txns,
            _directory(txn_id, txns, create=True) as txn,
        ):
            temporary = f".{_FILE}.othala-{secrets.token_hex(8)}"
            fd = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=txn
            )
            try:
                with os.fdopen(fd, "wb") as file:
                    file.write(data)
                    file.flush()
                    os.fchmod(file.fileno(), 0o600)
                    os.fsync(file.fileno())
                os.replace(temporary, _FILE, src_dir_fd=txn, dst_dir_fd=txn)
                os.fsync(txn)
            finally:
                with suppress(FileNotFoundError):
                    os.unlink(temporary, dir_fd=txn)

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
