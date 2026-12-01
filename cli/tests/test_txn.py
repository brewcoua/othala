import json
import os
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
