"""Run with OTHALA_RUST_BIN=target/debug/othala to include live wire checks."""

import json
import os
import select
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from othala.txn import JournalStore, TxnError, lock, new_journal

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")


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
