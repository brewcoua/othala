import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from othala.txn import JournalStore, new_journal


class LinkCommands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.home.mkdir()
        self.repo = self.root / "repo"
        self.state = self.home / ".local/state/othala"
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": "arch",
            "PATH": os.defpath,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "NO_COLOR": "1",
        }
        module = self.repo / "modules/tools/editor"
        self.source = module / "home/.config/editor"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("ours\n")
        (module / "module.json").write_text(
            '{"label":"Editor","description":"example","emit":["editor"]}'
        )
        emitter = module / "emit/editor"
        emitter.mkdir(parents=True)
        (emitter / "emit.toml").write_text(
            '[[output]]\npath = "{{ paths.generated }}/editor"\n'
            'template = "editor.j2"\nfallback = "default"\n'
        )
        (emitter / "editor.j2").write_text("template\n")
        (emitter / "default").write_text("fallback\n")
        self.target = self.home / ".config/editor"
        self.target.parent.mkdir()
        self.generated = self.state / "generated/editor"

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "othala", *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_conflict_backup_fallback_and_owned_unlink(self):
        self.target.write_text("mine\n")
        result = self.cli("link", "--dry-run")
        self.assertIn("plan: link ~/.config/editor", result.stderr)
        self.assertEqual(self.target.read_text(), "mine\n")
        self.assertFalse(self.state.exists())

        self.cli("link")
        self.assertEqual(
            os.readlink(self.target), os.path.relpath(self.source, self.target.parent)
        )
        (backup,) = (self.state / "backup").glob("*/.config/editor")
        self.assertEqual(backup.read_text(), "mine\n")
        self.assertEqual(self.generated.read_text(), "fallback\n")

        self.generated.write_text("rendered\n")
        self.cli("link", "editor")
        self.assertEqual(self.generated.read_text(), "rendered\n")
        self.cli("unlink", "--all", "editor", code=2)
        result = self.cli("unlink", code=1)
        self.assertIn("unlink needs module names, or --all", result.stderr)
        self.cli("unlink", "--all")
        self.assertFalse(self.target.is_symlink())
        self.target.parent.mkdir(exist_ok=True)
        self.target.symlink_to("/unrelated")
        self.cli("unlink", "editor")
        self.assertEqual(os.readlink(self.target), "/unrelated")

    def test_unfinished_transaction_blocks_mutation_but_not_dry_run(self):
        journal = new_journal("test", "othala test", [])
        store = JournalStore(self.state)
        store.save(journal, new=True)
        result = self.cli("link", "--no-input", code=1)
        self.assertIn(f"transaction {journal['id']} did not finish", result.stderr)
        self.assertFalse(self.target.is_symlink())
        self.cli("link", "--dry-run")
        self.assertEqual(store.load(journal["id"])["status"], "in-progress")
        self.cli("heal")
        self.cli("link")
        self.assertTrue(self.target.is_symlink())


if __name__ == "__main__":
    unittest.main()
