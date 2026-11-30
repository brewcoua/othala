"""Run with OTHALA_RUST_BIN=target/debug/othala to include live wire checks."""

import base64
import hashlib
import json
import os
import select
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from othala._txn_fs import Loc, TxnFs
from othala.paths import Paths
from othala.txn import Journal, JournalStore, TxnError, lock, new_journal, rollback, run

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")


class Apply(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name) / "home"
        self.home.mkdir()
        self.paths = Paths.from_env({"HOME": str(self.home)})
        self.store = JournalStore(self.paths.state)
        self.write = {
            "op": "write_file",
            "loc": {"root": "home", "rel": "parent/new"},
            "content": b"data\n",
            "mode": 0o640,
        }

    def test_dry_run_and_noop_leave_no_journal(self):
        plan = run(self.paths, "link", "othala link", [self.write], dry_run=True)
        self.assertEqual(plan.plan, ("write ~/parent/new",))
        self.assertEqual(plan.ok, 0)
        self.assertIsNone(plan.id)
        self.assertEqual(list(self.home.iterdir()), [])
        summary = run(self.paths, "link", "othala link", [self.write])
        self.assertIsNotNone(summary.id)
        self.assertEqual(summary.ok, 1)
        again = run(self.paths, "link", "othala link", [self.write])
        self.assertEqual(again.skipped, 1)
        self.assertIsNone(again.id)
        self.assertEqual(len(self.store.all()), 1)

    def test_unsupported_op_rejects_entire_plan_before_creating_lock(self):
        with self.assertRaisesRegex(TxnError, "unsupported.*fault"):
            run(
                self.paths,
                "link",
                "othala link",
                [self.write, {"op": "fault"}],
            )
        self.assertEqual(list(self.home.iterdir()), [])

    def test_reload_runs_after_writes_and_is_not_replayed_on_rollback(self):
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        called = self.home / "called"
        bat = bin_dir / "bat"
        bat.write_text(
            "#!/bin/sh\n"
            'test -f "$HOME/parent/new" || exit 99\n'
            'printf "%s\\n" "$@" >> "$HOME/called"\n'
            "exit 1\n"
        )
        bat.chmod(0o755)
        ops = [self.write, {"op": "reload", "hook": "bat-cache"}]
        with patch.dict(os.environ, {"HOME": str(self.home), "PATH": str(bin_dir)}):
            plan = run(self.paths, "theme", "othala theme", ops, dry_run=True)
            self.assertEqual(
                plan.plan, ("write ~/parent/new", "rebuild bat's theme cache")
            )
            self.assertFalse(called.exists())
            with self.assertLogs("othala.txn", "WARNING"):
                summary = run(self.paths, "theme", "othala theme", ops)
            txn_id = summary.id
            assert txn_id is not None
            journal = self.store.load(txn_id)
            self.assertEqual(journal["status"], "committed")
            self.assertEqual(
                journal["entries"][-1],
                {
                    "op": {"op": "reload", "hook": "bat-cache"},
                    "what": "rebuild bat's theme cache",
                    "status": "applied",
                    "undo": {"undo": "nothing"},
                    "error": "bat cache --build failed; bat keeps its previous colours",
                },
            )
            rollback(self.paths, txn_id)
        self.assertEqual(called.read_text(), "cache\n--build\n")
        self.assertFalse((self.home / "parent").exists())

    def test_invalid_reload_rejects_entire_plan_before_creating_lock(self):
        for hook in (
            {},
            {"hook": "unknown"},
            {"hook": "signal", "process": "--inverse", "signal": "USR2"},
            {"hook": "signal", "process": "foo", "signal": "USR2\0"},
        ):
            with (
                self.subTest(hook=hook),
                self.assertRaisesRegex(
                    TxnError, "invalid reload operation.*nothing was changed"
                ),
            ):
                run(
                    self.paths,
                    "theme",
                    "othala theme",
                    [self.write, {"op": "reload", **hook}],
                )
        self.assertEqual(list(self.home.iterdir()), [])

    def test_blocked_precheck_leaves_earlier_ready_op_untouched(self):
        (self.home / "blocked").mkdir()
        blocked = {**self.write, "loc": {"root": "home", "rel": "blocked"}}
        with (
            self.assertLogs("othala.txn", level="ERROR"),
            self.assertRaisesRegex(
                TxnError, "blocked is a directory; nothing was changed"
            ),
        ):
            run(self.paths, "link", "othala link", [self.write, blocked])
        self.assertEqual(self.store.all(), [])
        self.assertFalse((self.home / "parent").exists())

    def test_unfinished_journal_blocks_apply_but_not_dry_run(self):
        pending = new_journal("link", "othala link", [])
        self.store.save(pending)
        with self.assertRaisesRegex(TxnError, f"{pending['id']} did not finish"):
            run(self.paths, "link", "othala link", [self.write])
        plan = run(self.paths, "link", "othala link", [self.write], dry_run=True)
        self.assertEqual(plan.plan, ("write ~/parent/new",))
        self.assertFalse((self.home / "parent").exists())
        self.assertEqual(self.store.all(), [pending])

    def test_write_ahead_lock_and_stash_then_verify_failure_unwinds(self):
        original = self.home / "original"
        original.write_bytes(b"before\n")
        original.chmod(0o600)
        first = {**self.write, "loc": {"root": "home", "rel": "original"}}
        last = {**self.write, "loc": {"root": "home", "rel": "never"}}
        write = TxnFs.write_file

        def corrupt_second_write(
            fs: TxnFs, loc: Loc, data: bytes, mode: int, *, parents_mode: int = 0o755
        ) -> None:
            if loc == Loc("home", "parent/new"):
                (journal,) = self.store.pending()
                entries = journal["entries"]
                self.assertEqual(
                    [e["status"] for e in entries], ["applied", "applying", "pending"]
                )
                self.assertEqual(entries[1]["undo"]["prev"], {"was": "absent"})
                stash = self.store.state / entries[0]["undo"]["prev"]["stash"]["rel"]
                self.assertEqual(stash.read_bytes(), b"before\n")
                self.assertEqual(stat.S_IMODE(stash.stat().st_mode), 0o600)
                with (
                    self.assertRaisesRegex(TxnError, "another othala"),
                    lock(self.paths.state, wait=0),
                ):
                    self.fail("apply did not hold the shared lock")
                data = b"bad\n"
            write(fs, loc, data, mode, parents_mode=parents_mode)

        with (
            patch.object(
                TxnFs, "write_file", autospec=True, side_effect=corrupt_second_write
            ),
            self.assertRaisesRegex(TxnError, "changes reverted.*does not hold"),
        ):
            run(self.paths, "link", "othala link", [first, self.write, last])
        self.assertEqual(original.read_bytes(), b"before\n")
        self.assertEqual(stat.S_IMODE(original.stat().st_mode), 0o600)
        self.assertFalse((self.home / "parent").exists())
        self.assertFalse((self.home / "never").exists())
        (journal,) = self.store.all()
        self.assertEqual(journal["status"], "rolled-back")
        self.assertEqual(
            [e["status"] for e in journal["entries"]],
            ["reverted", "reverted", "pending"],
        )
        self.assertIn("does not hold", journal["entries"][1]["error"])

    def test_journal_save_failure_stops_without_reverting(self):
        last = {**self.write, "loc": {"root": "home", "rel": "never"}}
        first = {**self.write, "loc": {"root": "home", "rel": "first"}}
        save = JournalStore.save

        def fail_before_second_apply(
            store: JournalStore, journal: Journal, *, new: bool = False
        ) -> None:
            if journal["entries"][1]["status"] == "applying":
                raise OSError("could not persist undo")
            save(store, journal, new=new)

        with (
            patch.object(
                JournalStore,
                "save",
                autospec=True,
                side_effect=fail_before_second_apply,
            ),
            self.assertRaisesRegex(
                TxnError, "stopped without reverting: could not persist undo"
            ) as caught,
        ):
            run(self.paths, "link", "othala link", [first, self.write, last])
        (journal,) = self.store.pending()
        self.assertIn(
            f"othala txn rollback {journal['id']}", caught.exception.hint or ""
        )
        self.assertEqual(
            [e["status"] for e in journal["entries"]], ["applied", "pending", "pending"]
        )
        self.assertTrue((self.home / "first").exists())
        self.assertFalse((self.home / "never").exists())
        self.assertFalse((self.home / "parent").exists())
        rollback(self.paths, journal["id"])
        self.assertFalse((self.home / "first").exists())

    def test_best_effort_op_failure_is_a_warning_and_never_reverted(self):
        first = {**self.write, "loc": {"root": "home", "rel": "first"}}
        second = {**self.write, "loc": {"root": "home", "rel": "second"}}
        last = {**self.write, "loc": {"root": "home", "rel": "last"}}
        write = TxnFs.write_file

        def corrupt_second(
            fs: TxnFs, loc: Loc, data: bytes, mode: int, *, parents_mode: int = 0o755
        ) -> None:
            write(fs, loc, b"bad\n" if loc.rel == "second" else data, mode)

        with (
            patch(
                "othala.txn.reversibility",
                lambda kind: "none" if kind == "write_file" else "full",
            ),
            patch.object(
                TxnFs, "write_file", autospec=True, side_effect=corrupt_second
            ),
            self.assertLogs("othala.txn", "WARNING") as logs,
        ):
            summary = run(self.paths, "link", "othala link", [first, second, last])
            self.assertIn("does not hold", logs.output[0])
            txn_id = summary.id
            assert txn_id is not None
            self.assertEqual(summary.ok, 3)
            self.assertEqual(
                [e["status"] for e in self.store.load(txn_id)["entries"]],
                ["applied"] * 3,
            )
            self.assertIn(
                "does not hold", self.store.load(txn_id)["entries"][1]["error"]
            )
            self.assertEqual(
                rollback(self.paths, txn_id),
                ["write ~/first", "write ~/second", "write ~/last"][::-1],
            )
        for name in ("first", "second", "last"):
            self.assertTrue((self.home / name).exists())
        self.assertEqual(self.store.load(txn_id)["status"], "rolled-back")

    def test_existing_backup_fails_apply_without_overwriting_either_file(self):
        link = self.home / "link"
        backup = self.home / "backup"
        link.write_bytes(b"original\n")
        backup.write_bytes(b"older backup\n")
        op = {
            "op": "symlink",
            "link": {"root": "home", "rel": "link"},
            "target": "elsewhere",
            "backup": {"root": "home", "rel": "backup"},
        }
        with self.assertRaisesRegex(
            TxnError, "changes reverted.*backup.*already exists"
        ):
            run(self.paths, "link", "othala link", [self.write, op])
        self.assertEqual(link.read_bytes(), b"original\n")
        self.assertEqual(backup.read_bytes(), b"older backup\n")
        self.assertFalse((self.home / "parent").exists())

    def test_new_journal_never_overwrites_existing_id(self):
        kept = new_journal("link", "othala earlier", [])
        kept["status"] = "committed"
        self.store.save(kept)

        def with_existing_id(scope: str, command: str, entries: list) -> Journal:
            journal = new_journal(scope, command, entries)
            journal["id"] = kept["id"]
            return journal

        with (
            patch("othala.txn.new_journal", side_effect=with_existing_id),
            self.assertRaisesRegex(TxnError, "transaction.*already exists"),
        ):
            run(self.paths, "link", "othala link", [self.write])
        self.assertEqual(self.store.load(kept["id"]), kept)
        self.assertFalse((self.home / "parent").exists())


class TransactionStorage(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.state = self.root / "state"
        self.store = JournalStore(self.state)

    def test_reads_do_not_create_state(self):
        self.assertEqual(self.store.all(), [])
        self.assertEqual(self.store.pending(), [])
        with self.assertRaisesRegex(TxnError, "no transaction"):
            self.store.load("20260925-104200-0001")
        with self.assertRaisesRegex(TxnError, "not a transaction id"):
            self.store.load("../outside")
        self.assertFalse(self.state.exists())

    def test_save_failure_leaves_old_journal_and_no_temp_file(self):
        journal = new_journal("link", "othala link", [])
        with lock(self.state):
            self.store.save(journal)
            path = self.state / "txn" / journal["id"] / "journal.json"
            before = path.read_bytes()
            journal["status"] = "committed"
            with (
                patch("othala.txn.os.replace", side_effect=OSError("rename failed")),
                self.assertRaisesRegex(OSError, "rename failed"),
            ):
                self.store.save(journal)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_prune_preserves_pending_and_newest_slots(self):
        for index in reversed(range(22)):
            journal = new_journal("link", "othala link", [])
            journal["id"] = f"20260925-104200-{index:04x}"
            if index != 0:
                journal["status"] = "committed"
            self.store.save(journal)
        self.store.prune()
        self.assertEqual(
            [j["id"] for j in self.store.all()],
            [f"20260925-104200-{i:04x}" for i in (0, *range(2, 22))],
        )
        self.assertEqual(
            [j["id"] for j in self.store.pending()], ["20260925-104200-0000"]
        )

    def test_unsupported_or_oversized_journal_is_skipped(self):
        journal = new_journal("link", "othala link", [])
        self.store.save(journal)
        path = self.state / "txn" / journal["id"] / "journal.json"
        with path.open("wb") as file:
            file.truncate((16 << 20) + 1)
        with self.assertRaisesRegex(TxnError, "larger than"):
            self.store.load(journal["id"])
        path.write_text(json.dumps({**journal, "format": 2}), encoding="utf-8")
        with self.assertRaisesRegex(TxnError, "journal format 2"):
            self.store.load(journal["id"])
        with self.assertLogs("othala.txn", level="WARNING"):
            self.assertEqual(self.store.all(), [])

    def test_journal_does_not_traverse_symlinked_id_directory(self):
        journal = new_journal("link", "othala link", [])
        outside = self.root / "outside"
        outside.mkdir()
        txn = self.state / "txn"
        txn.mkdir(parents=True)
        (txn / journal["id"]).symlink_to(outside)
        with self.assertRaises(OSError):
            self.store.save(journal)
        with self.assertRaises(OSError):
            self.store.load(journal["id"])
        self.assertEqual(list(outside.iterdir()), [])

    def test_lock_waits_without_truncating_then_releases_on_error(self):
        self.state.mkdir()
        path = self.state / "othala.lock"
        path.write_bytes(b"existing")
        inode = path.stat().st_ino
        with self.assertRaisesRegex(ValueError, "body failed"), lock(self.state):
            with (
                self.assertLogs("othala.txn", level="INFO") as logged,
                self.assertRaisesRegex(TxnError, "another othala"),
                lock(self.state, wait=0.2),
            ):
                self.fail("the second lock was acquired")
            self.assertEqual(len(logged.records), 1)
            raise ValueError("body failed")
        with lock(self.state, wait=0):
            self.assertEqual(path.stat().st_ino, inode)
            self.assertEqual(path.read_bytes(), b"existing")

    def test_lock_refuses_symlink(self):
        self.state.mkdir()
        outside = self.root / "outside"
        outside.write_bytes(b"keep")
        (self.state / "othala.lock").symlink_to(outside)
        with self.assertRaises(OSError), lock(self.state):
            self.fail("symlinked lock was acquired")
        self.assertEqual(outside.read_bytes(), b"keep")


class Recovery(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name) / "home"
        self.home.mkdir()
        self.paths = Paths.from_env({"HOME": str(self.home)})
        self.store = JournalStore(self.paths.state)
        journal = new_journal(
            "link",
            "othala link",
            [
                {
                    "op": {
                        "op": "symlink",
                        "link": {"root": "home", "rel": "link"},
                        "target": "new",
                        "backup": None,
                        "replace_link": False,
                    },
                    "what": "link new",
                    "status": "applying",
                    "undo": {"undo": "path", "prev": {"was": "absent"}, "made": []},
                },
            ],
        )
        self.store.save(journal)
        self.txn_id = journal["id"]
        self.journal_file = self.store.state / "txn" / self.txn_id / "journal.json"
        (self.home / "link").symlink_to("new")

    def test_unsupported_touched_op_refuses_before_any_revert(self):
        journal = self.store.load(self.txn_id)
        journal["entries"].insert(
            0,
            {
                "op": {"op": "fault"},
                "what": "guard the shell rc files",
                "status": "reverting",
                "undo": {"undo": "nothing"},
            },
        )
        self.store.save(journal)
        before = self.journal_file.read_bytes()
        with self.assertRaisesRegex(TxnError, "unsupported.*fault"):
            rollback(self.paths, self.txn_id)
        self.assertEqual((self.home / "link").readlink(), Path("new"))
        self.assertEqual(self.journal_file.read_bytes(), before)

    def test_dry_run_lists_touched_ops_without_lock_or_writes(self):
        before = self.journal_file.read_bytes()
        self.assertEqual(rollback(self.paths, self.txn_id, dry_run=True), ["link new"])
        self.assertEqual(self.journal_file.read_bytes(), before)
        self.assertFalse((self.store.state / "othala.lock").exists())
        self.assertEqual((self.home / "link").readlink(), Path("new"))

    def test_move_and_mkdir_reverse_in_order_and_leave_nonempty_directories(self):
        (self.home / "new/deep").mkdir(parents=True)
        (self.home / "new/deep/file").write_bytes(b"moved")
        (self.home / "new/keep").write_bytes(b"mine")
        new = {"root": "home", "rel": "new"}
        deep = {"root": "home", "rel": "new/deep"}
        journal = self.store.load(self.txn_id)
        journal["entries"] = [
            {
                "op": {"op": "mkdir", "loc": new, "mode": 0o755},
                "what": "create new/",
                "status": "applied",
                "undo": {"undo": "path", "prev": {"was": "absent"}, "made": [new]},
            },
            {
                "op": {
                    "op": "move",
                    "from": {"root": "home", "rel": "original"},
                    "to": {"root": "home", "rel": "new/deep/file"},
                },
                "what": "move file",
                "status": "applying",
                "undo": {"undo": "path", "prev": {"was": "absent"}, "made": [deep]},
            },
        ]
        self.store.save(journal)
        self.assertEqual(
            rollback(self.paths, self.txn_id), ["move file", "create new/"]
        )
        self.assertEqual((self.home / "original").read_bytes(), b"moved")
        self.assertFalse((self.home / "new/deep").exists())
        self.assertEqual((self.home / "new/keep").read_bytes(), b"mine")

    def test_move_rollback_recreates_the_original_parent(self):
        # Rust fails here; this is a deliberate Python divergence.
        (self.home / "new").mkdir()
        (self.home / "new/file").write_bytes(b"moved")
        journal = self.store.load(self.txn_id)
        journal["entries"] = [
            {
                "op": {
                    "op": "move",
                    "from": {"root": "home", "rel": "gone/dir/original"},
                    "to": {"root": "home", "rel": "new/file"},
                },
                "what": "move file",
                "status": "applied",
                "undo": {"undo": "path", "prev": {"was": "absent"}, "made": []},
            }
        ]
        self.store.save(journal)
        self.assertEqual(rollback(self.paths, self.txn_id), ["move file"])
        self.assertEqual((self.home / "gone/dir/original").read_bytes(), b"moved")
        self.assertFalse((self.home / "new/file").exists())

    def test_symlink_parent_cannot_escape_root(self):
        outside = self.home.parent / "outside"
        outside.mkdir()
        (outside / "link").symlink_to("new")
        (self.home / "escape").symlink_to("../outside")
        journal = self.store.load(self.txn_id)
        journal["entries"][0]["op"]["link"]["rel"] = "escape/link"
        self.store.save(journal)
        with self.assertLogs(level="ERROR"), self.assertRaisesRegex(OSError, "escapes"):
            rollback(self.paths, self.txn_id)
        self.assertEqual((outside / "link").readlink(), Path("new"))
        self.assertEqual(self.store.load(self.txn_id)["status"], "revert-failed")

    def test_relative_symlink_parent_that_stays_in_root_is_allowed(self):
        real = self.home / "real"
        real.mkdir()
        (real / "link").symlink_to("new")
        (self.home / "parent").mkdir()
        (self.home / "parent/alias").symlink_to("../real")
        journal = self.store.load(self.txn_id)
        journal["entries"][0]["op"]["link"]["rel"] = "parent/alias/link"
        self.store.save(journal)
        rollback(self.paths, self.txn_id)
        self.assertFalse((real / "link").is_symlink())
        self.assertTrue((self.home / "parent/alias").is_symlink())

    def test_committed_rollback_refuses_older_transaction(self):
        journal = self.store.load(self.txn_id)
        journal["status"] = "committed"
        self.store.save(journal)
        newer = new_journal("link", "othala link", [])
        newer["id"] = "99991231-235959-ffff"
        self.store.save(newer)
        before = self.journal_file.read_bytes()
        with self.assertRaisesRegex(TxnError, "not the latest"):
            rollback(self.paths, self.txn_id)
        self.assertEqual(self.journal_file.read_bytes(), before)
        self.assertTrue((self.home / "link").is_symlink())


# Applies three writes. The child announces each stage on stdout and waits for the
# presses the test sends: "applying" inside the second write, "reverting" inside
# the first revert step (only when a second press is expected).
SIGINT_CHILD = """\
import sys, time
from othala import txn
from othala._txn_fs import TxnFs
from othala.paths import Paths
from othala.txn import TxnError, run

presses = int(sys.argv[1])
write, unlink = TxnFs.write_file, TxnFs.unlink

def wait(stage, count):
    print(stage, flush=True)
    while txn._interrupts.count < count:
        time.sleep(0.01)

def write_file(fs, loc, data, mode, **kwargs):
    write(fs, loc, data, mode, **kwargs)
    if loc.rel == "two":
        wait("applying", 1)

def unlink_file(fs, loc):
    if loc.rel == "two" and presses > 1:
        wait("reverting", 2)
    unlink(fs, loc)

TxnFs.write_file, TxnFs.unlink = write_file, unlink_file
ops = [
    {"op": "write_file", "loc": {"root": "home", "rel": name},
     "content": b"x\\n", "mode": 0o600}
    for name in ("one", "two", "three")
]
try:
    run(Paths.from_env(), "link", "othala link", ops)
except TxnError as error:
    print("error:", error, flush=True)
    sys.exit(3)
"""


def sigint_child(root: Path, env: dict[str, str], presses: int) -> str:
    """Run the child, send `presses` real SIGINTs, and return its error line."""
    child = subprocess.Popen(
        [sys.executable, "-c", SIGINT_CHILD, str(presses)],
        cwd=root,
        env={**env, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert child.stdout is not None
    try:
        for stage in ("applying", "reverting")[:presses]:
            assert child.stdout.readline().strip() == stage
            child.send_signal(signal.SIGINT)
        out, err = child.communicate(timeout=10)
    finally:
        child.kill()
    assert child.returncode == 3, (child.returncode, out, err)
    return out.strip().splitlines()[-1]


class Interrupt(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "XDG_STATE_HOME": str(self.root / "state")}
        self.store = JournalStore(Paths.from_env(self.env).state)

    def test_first_ctrl_c_finishes_the_step_and_reverts(self):
        error = sigint_child(self.root, self.env, 1)
        self.assertRegex(error, "link failed, changes reverted: interrupted")
        self.assertEqual(list(self.home.iterdir()), [])
        (journal,) = self.store.all()
        self.assertEqual(journal["status"], "rolled-back")
        self.assertEqual(
            [e["status"] for e in journal["entries"]],
            ["reverted", "reverted", "pending"],
        )

    def test_second_ctrl_c_abandons_the_revert_for_rollback(self):
        error = sigint_child(self.root, self.env, 2)
        self.assertRegex(error, "could not be fully reverted: revert abandoned")
        (journal,) = self.store.pending()
        self.assertEqual(
            [e["status"] for e in journal["entries"]],
            ["applied", "reverted", "pending"],
        )
        self.assertTrue((self.home / "one").exists())
        self.assertEqual(rollback(self.paths_for_env(), journal["id"]), ["write ~/one"])
        self.assertEqual(list(self.home.iterdir()), [])

    def paths_for_env(self) -> Paths:
        return Paths.from_env(self.env)


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class RustInterop(unittest.TestCase):
    def setUp(self):
        assert RUST_BIN is not None
        self.bin = Path(RUST_BIN).resolve(strict=True)
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.home = self.root / "home"
        self.home.mkdir()
        checkout = self.root / "repo"
        module = checkout / "modules/tools/zsh"
        (module / "home").mkdir(parents=True)
        (module / "home/.zshenv").write_text("env\n", encoding="utf-8")
        (module / "module.json").write_text(
            '{"label":"Zsh","description":"fixture"}', encoding="utf-8"
        )
        self.state = self.root / "xdg-state/othala"
        self.store = JournalStore(self.state)
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(checkout),
            "XDG_STATE_HOME": str(self.state.parent),
            "NO_COLOR": "1",
            "PATH": os.defpath,
        }
        self.paths = Paths.from_env(self.env)

    def cli(self, *args: str) -> str:
        completed = subprocess.run(
            [self.bin, "--no-input", *args],
            env=self.env,
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stdout

    def test_rust_can_heal_its_journal_after_python_rewrites_it(self):
        self.cli("link", "zsh")
        self.cli("unlink", "zsh")
        journals = self.store.all()
        self.assertEqual(len(journals), 2)
        journal = next(j for j in journals if "unlink" in j["command"])
        txn_dir = self.state / "txn" / journal["id"]
        path = txn_dir / "journal.json"
        self.assertEqual(
            json.loads(self.cli("txn", "show", journal["id"], "--json")), journal
        )
        self.assertEqual(journal["entries"][0]["undo"]["undo"], "trashed")
        self.assertTrue((txn_dir / "trash/0").is_symlink())
        before = path.read_bytes()
        with lock(self.state):
            self.store.save(journal)
            self.assertEqual(path.read_bytes(), before)
            # Death during apply: Rust should be able to use the original trash.
            journal["status"] = "in-progress"
            journal["entries"][0]["status"] = "applying"
            self.store.save(journal)
        self.assertEqual(self.store.pending(), [journal])
        self.cli("heal")
        self.assertTrue((self.home / ".zshenv").is_symlink())
        self.assertEqual(self.store.load(journal["id"])["status"], "rolled-back")
        self.assertEqual(self.store.pending(), [])

    def test_rust_reads_and_heals_journals_left_by_ctrl_c(self):
        sigint_child(self.root, self.env, 1)
        (done,) = self.store.all()
        self.assertEqual(
            json.loads(self.cli("txn", "show", done["id"], "--json")), done
        )
        self.assertEqual(done["status"], "rolled-back")
        sigint_child(self.root, self.env, 2)
        (journal,) = self.store.pending()
        self.assertEqual(journal["status"], "in-progress")
        self.assertEqual(
            json.loads(self.cli("txn", "show", journal["id"], "--json")), journal
        )
        self.cli("heal")
        self.assertEqual(self.store.load(journal["id"])["status"], "rolled-back")
        self.assertEqual(list(self.home.iterdir()), [])

    def test_rust_observes_and_undoes_all_python_filesystem_ops(self):
        def home(rel: str) -> dict[str, str]:
            return {"root": "home", "rel": rel}

        original = self.home / "settings"
        original.write_bytes(b"original\n")
        original.chmod(0o640)
        (self.home / "link").write_bytes(b"previous link destination")
        (self.home / "move-from").write_bytes(b"moving")
        (self.home / "old/deep").mkdir(parents=True)
        (self.home / "old/deep/link").symlink_to("../../settings")
        summary = run(
            self.paths,
            "link",
            "othala link",
            [
                {
                    "op": "write_file",
                    "loc": home("settings"),
                    "content": b"new",
                    "mode": 0o600,
                },
                {"op": "mkdir", "loc": home("created/deep"), "mode": 0o750},
                {
                    "op": "symlink",
                    "link": home("link"),
                    "target": "settings",
                    "backup": {"root": "state", "rel": "backup/test/link"},
                },
                {"op": "move", "from": home("move-from"), "to": home("moved/file")},
                {
                    "op": "remove",
                    "loc": home("old/deep/link"),
                    "prune_up_to": home("old"),
                },
            ],
        )
        self.assertEqual(summary.ok, 5)
        assert summary.id is not None
        journal = self.store.load(summary.id)
        self.assertEqual(
            json.loads(self.cli("txn", "show", summary.id, "--json")), journal
        )
        self.assertEqual(journal["status"], "committed")
        self.assertNotIn("content", journal["entries"][0]["op"])
        self.assertEqual(
            stat.S_IMODE((self.home / "created/deep").stat().st_mode), 0o750
        )
        self.assertFalse((self.home / "old/deep").exists())
        self.assertTrue((self.home / "old").is_dir())
        self.cli("--yes", "txn", "rollback", summary.id)
        self.assertEqual(original.read_bytes(), b"original\n")
        self.assertEqual(stat.S_IMODE(original.stat().st_mode), 0o640)
        self.assertEqual(
            (self.home / "link").read_bytes(), b"previous link destination"
        )
        self.assertEqual((self.home / "move-from").read_bytes(), b"moving")
        self.assertEqual(os.readlink(self.home / "old/deep/link"), "../../settings")
        self.assertFalse((self.home / "created").exists())
        self.assertFalse((self.home / "moved").exists())

    def test_rust_heals_python_process_exit_between_apply_and_verify(self):
        original = self.home / "settings"
        original.write_bytes(b"before\n")
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                """\
import os
from othala._txn_fs import TxnFs
from othala.paths import Paths
from othala.txn import run

write = TxnFs.write_file
def exit_after_write(fs, loc, data, mode, **kwargs):
    write(fs, loc, data, mode, **kwargs)
    if loc.root == "home":
        os._exit(87)

TxnFs.write_file = exit_after_write
run(Paths.from_env(), "link", "othala link", [
    {"op": "write_file", "loc": {"root": "home", "rel": "settings"},
     "content": b"after\\n", "mode": 0o600},
])
""",
            ],
            cwd=self.root,
            env={**self.env, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(child.returncode, 87, child.stderr)
        self.assertEqual(original.read_bytes(), b"after\n")
        (journal,) = self.store.pending()
        self.assertEqual(journal["entries"][0]["status"], "applying")
        self.cli("heal")
        self.assertEqual(original.read_bytes(), b"before\n")
        self.assertEqual(self.store.load(journal["id"])["status"], "rolled-back")

    def test_python_resumes_rust_trash_recovery_after_interruption(self):
        module_home = Path(self.paths.root) / "modules/tools/zsh/home"
        original = module_home / "nested/deep/config"
        original.parent.mkdir(parents=True)
        original.write_text("conf\n", encoding="utf-8")
        (original.parent.parent / "keep").write_text("keep\n", encoding="utf-8")
        self.cli("link", "zsh")
        linked = self.home / "nested/deep/config"
        target = os.readlink(linked)
        original.unlink()
        original.parent.rmdir()
        self.cli("link", "zsh")
        self.assertFalse(linked.parent.exists())
        (journal, index) = next(
            (j, i)
            for j in self.store.all()
            for i, entry in enumerate(j["entries"])
            if entry["op"]["op"] == "remove"
        )
        trash = self.state / "txn" / journal["id"] / f"trash/{index}"
        self.assertEqual(os.readlink(trash), target)
        journal["status"] = "in-progress"
        journal["entries"][index]["status"] = "applying"
        self.store.save(journal)
        save = JournalStore.save

        def stop_before_recording_revert(store: JournalStore, current: Journal) -> None:
            if current["entries"][index]["status"] == "reverted":
                self.assertEqual(os.readlink(linked), target)
                self.assertEqual(
                    store.load(journal["id"])["entries"][index]["status"], "reverting"
                )
                raise KeyboardInterrupt
            save(store, current)

        with (
            patch.object(
                JournalStore,
                "save",
                autospec=True,
                side_effect=stop_before_recording_revert,
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            rollback(self.paths, journal["id"])
        self.assertFalse(trash.is_symlink())
        rollback(self.paths, journal["id"])
        self.assertEqual(os.readlink(linked), target)
        self.assertFalse(trash.is_symlink())
        self.assertEqual(
            json.loads(self.cli("txn", "show", journal["id"], "--json"))["status"],
            "rolled-back",
        )

    def test_python_rolls_back_rust_link_and_its_backup(self):
        path = self.home / ".zshenv"
        path.write_text("mine\n", encoding="utf-8")
        path.chmod(0o640)
        original_inode = path.stat().st_ino
        self.cli("link", "zsh")
        self.assertTrue(path.is_symlink())
        (journal,) = self.store.all()
        rollback(self.paths, journal["id"])
        self.assertEqual(path.read_text(encoding="utf-8"), "mine\n")
        self.assertEqual(path.stat().st_ino, original_inode)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_python_keeps_rust_link_backup_if_user_replaced_link(self):
        path = self.home / ".zshenv"
        path.write_bytes(b"before\n")
        self.cli("link", "zsh")
        (journal,) = self.store.all()
        backup = self.state / journal["entries"][0]["op"]["backup"]["rel"]
        path.unlink()
        path.write_bytes(b"user replacement\n")
        rollback(self.paths, journal["id"])
        self.assertEqual(path.read_bytes(), b"user replacement\n")
        self.assertEqual(backup.read_bytes(), b"before\n")

    def test_python_retries_missing_rust_stash_and_restores_original_mode(self):
        template = Path(self.paths.root) / "modules/tools/zsh/merge/settings.json"
        template.parent.mkdir()
        template.write_bytes(b'{"theme":"dark"}\n')
        settings = self.home / "settings.json"
        original = b'{ "by-user": true }\n'
        settings.write_bytes(original)
        settings.chmod(0o640)
        self.cli("link", "zsh")
        self.assertEqual(
            json.loads(settings.read_bytes()), {"by-user": True, "theme": "dark"}
        )
        (journal,) = self.store.all()
        index = next(
            i
            for i, e in enumerate(journal["entries"])
            if e["undo"].get("prev", {}).get("was") == "file"
        )
        stash = self.state / journal["entries"][index]["undo"]["prev"]["stash"]["rel"]
        self.assertEqual(stash.read_bytes(), original)
        saved = stash.with_name("held")
        stash.rename(saved)
        with (
            self.assertLogs("othala.txn", level="ERROR"),
            self.assertRaisesRegex(TxnError, "saved copy.*gone"),
        ):
            rollback(self.paths, journal["id"])
        failed = self.store.load(journal["id"])
        self.assertEqual(failed["status"], "revert-failed")
        self.assertEqual(failed["entries"][index]["status"], "revert-failed")
        self.assertIn("saved copy", failed["entries"][index]["error"])
        self.assertFalse((self.home / ".zshenv").is_symlink())
        saved.rename(stash)
        rollback(self.paths, journal["id"])
        self.assertEqual(settings.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o640)
        self.assertEqual(self.store.load(journal["id"])["status"], "rolled-back")

    def test_python_reverses_rust_legacy_wallpaper_move(self):
        # A 1x1 PNG. The matching legacy checksum ensures Rust never fetches the URL.
        image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+/KJUAAAAASUVORK5CYII="
        )
        assets = Path(self.paths.root) / "assets"
        assets.mkdir()
        (assets / "fonts.json").write_bytes(b"{}")
        (assets / "wallpapers.json").write_text(
            json.dumps(
                {
                    "tiny": {
                        "source_url": "https://example.invalid/tiny.png",
                        "sha256": hashlib.sha256(image).hexdigest(),
                        "bytes": len(image),
                    }
                }
            ),
            encoding="utf-8",
        )
        legacy = Path(self.paths.data) / "wallpapers/tiny.png"
        legacy.parent.mkdir(parents=True)
        (legacy.parent / "keep").touch()
        legacy.write_bytes(image)
        package = self.home / ".local/share/wallpapers/tiny"
        self.cli("assets", "fetch", "tiny")
        self.assertFalse(legacy.exists())
        self.assertTrue(package.is_dir())
        (journal,) = self.store.all()
        self.assertEqual(
            [e["op"]["op"] for e in journal["entries"]], ["move", "write_file"]
        )
        rollback(self.paths, journal["id"])
        self.assertEqual(legacy.read_bytes(), image)
        self.assertFalse(package.exists())

    def test_rust_waits_on_python_lock_and_proceeds_after_release(self):
        with lock(self.state):
            self.assertEqual(
                stat.S_IMODE((self.state / "othala.lock").stat().st_mode), 0o600
            )
            child = subprocess.Popen(
                [self.bin, "--no-input", "link", "zsh"],
                env=self.env,
                cwd=self.root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            pipe = child.stderr
            assert pipe is not None
            self.addCleanup(pipe.close)
            self.addCleanup(child.wait)
            self.addCleanup(child.kill)
            readable, _, _ = select.select([pipe], [], [], 5)
            self.assertTrue(readable, "Rust did not report waiting for the lock")
            self.assertIn(b"waiting for another othala", pipe.readline())
            self.assertFalse((self.home / ".zshenv").is_symlink())
        _, stderr = child.communicate(timeout=5)
        self.assertEqual(child.returncode, 0, stderr)
        self.assertTrue((self.home / ".zshenv").is_symlink())
