import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ModuleCommands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.local = self.home / ".config/othala/local.toml"
        self.local.parent.mkdir(parents=True)
        self.state = self.home / ".local/state/othala"
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": "arch",
            "PATH": f"{self.root / 'bin'}{os.pathsep}{os.defpath}",
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "NO_COLOR": "1",
        }
        # `module add` asks pacman what is installed; none of these modules declares a package.
        (self.root / "bin").mkdir()
        pacman = self.root / "bin/pacman"
        pacman.write_text("#!/bin/sh\n")
        pacman.chmod(0o755)
        self.put_module("base")
        self.put_module("editor", requires=["base"])

    def put_module(self, name, *, layer="tools", **fields):
        module = self.repo / "modules" / layer / name
        module.mkdir(parents=True)
        (module / "module.json").write_text(
            json.dumps({"label": name.title(), "description": "example", **fields})
        )
        return module

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "othala", *args],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_list_alias_and_show(self):
        self.local.write_text('[modules]\nenabled = ["editor"]\n')
        editor = self.repo / "modules/tools/editor"
        (editor / "home").mkdir()
        (editor / "home/.editorrc").touch()
        self.assertEqual(self.cli("module").stdout, self.cli("mod", "list").stdout)
        rows = json.loads(self.cli("module", "list", "--json").stdout)
        self.assertEqual(
            [(row["name"], row["enabled"]) for row in rows],
            [("base", True), ("editor", True)],
        )
        self.assertEqual(
            list(rows[0]),
            [
                "name",
                "layer",
                "label",
                "description",
                "enabled",
                "runs_here",
                "requires",
            ],
        )
        text = self.cli("mod", "show", "editor").stdout
        for line in ("editor (tools): Editor", "requires:  base", "  ~/.editorrc"):
            self.assertIn(f"{line}\n", text)
        self.cli("module", "add", code=2)
        self.cli("module", "show", "../editor", code=2)
        self.assertFalse(self.state.exists())

    def test_dry_run_add_and_rollback_preserve_local_configuration(self):
        before = '# mine\npreset = "ember"\n\n[modules]\nenabled = [] # chosen\n\n[update]\nrequire_signed = true\n'
        self.local.write_text(before)
        result = self.cli("mod", "add", "editor", "--dry-run", "base")
        self.assertIn("plan: write ~/.config/othala/local.toml", result.stderr)
        self.assertFalse(self.state.exists())
        self.assertEqual(self.local.read_text(), before)

        self.cli("mod", "add", "editor")
        enabled = before.replace("[]", '["base", "editor"]')
        self.assertEqual(self.local.read_text(), enabled)
        # One transaction per module, as the Rust othala makes them.
        journals = json.loads(self.cli("txn", "list", "--json").stdout)
        self.assertEqual(len(journals), 2)
        for journal in sorted(journals, key=lambda j: j["id"], reverse=True):
            self.cli("-y", "txn", "rollback", journal["id"])
        self.assertEqual(self.local.read_text(), before)

    def test_remove_checks_dependents_and_preserves_other_settings(self):
        before = '# mine\npreset = "ember"\n\n[modules]\nenabled = ["base", "editor"] # chosen\n'
        self.local.write_text(before)
        blocked = self.cli("module", "rm", "base", code=1)
        self.assertIn(
            "module base is required by editor, which stays enabled", blocked.stderr
        )
        self.assertEqual(self.local.read_text(), before)
        self.cli("module", "rm", "base", "editor")
        self.assertEqual(
            self.local.read_text(), before.replace('["base", "editor"]', "[]")
        )

    def test_add_validates_every_module_before_writing(self):
        self.put_module("desktop", layer="desktop")
        self.env["OTHALA_OS_ID"] = "fedora"
        self.local.write_text("[modules]\nenabled = []\n")
        result = self.cli("module", "add", "editor", "desktop", code=1)
        self.assertIn(
            "the desktop layer, which does not run on this machine", result.stderr
        )
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")
        self.assertFalse(list((self.state / "txns").glob("*.json")))

    def test_first_remove_starts_from_the_default_list(self):
        self.cli("module", "rm", "editor")
        text = self.local.read_text()
        self.assertTrue(text.startswith("# othala machine configuration"))
        self.assertTrue(text.endswith('\n[modules]\nenabled = ["base"]\n'))


if __name__ == "__main__":
    unittest.main()
