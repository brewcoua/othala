"""Run with OTHALA_RUST_BIN=target/debug/othala to include live wire checks."""

import base64
import hashlib
import json
import os
import select
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from othala.paths import Paths
from othala.txn import Journal, JournalStore, TxnError, lock, new_journal, rollback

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
                "op": {"op": "guard_files"},
                "what": "guard the shell rc files",
                "status": "reverting",
                "undo": {"undo": "nothing"},
            },
        )
        self.store.save(journal)
        before = self.journal_file.read_bytes()
        with self.assertRaisesRegex(TxnError, "unsupported.*guard_files"):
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
