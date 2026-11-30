import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from othala import merge, txn
from othala.paths import Paths
from othala.txn import JournalStore

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")
RC = ".config/appsrc"
SETTINGS = ".config/app/settings.json"


class Sandboxed(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
        self.calls = self.root / "calls.log"
        self.state = self.home / ".local/state/othala"
        self.local = self.home / ".config/othala/local.toml"
        self.bin.mkdir()
        self.home.mkdir()
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": "arch",
            "PATH": f"{self.bin}{os.pathsep}{os.defpath}",
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "NO_COLOR": "1",
        }
        self.module = self.repo / "modules/tools/app"
        self.fragment(RC, "[General]\nColorScheme=Dark\nFont=A\n")
        self.fragment(SETTINGS, '{"theme": "dark", "packages": ["a"], "n": 1.5}')
        (self.module / "module.json").write_text(
            '{"label":"App","description":"example"}'
        )
        self.local.parent.mkdir(parents=True)
        self.local.write_text('[modules]\nenabled = ["app"]\n')

    def fragment(self, rel, text):
        path = self.module / "merge" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def stub(self, name):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> {self.calls}\n')
        path.chmod(0o755)

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "othala", *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def journals(self):
        return JournalStore(self.state).all()


class MergeCommands(Sandboxed):
    def test_json_merge_keeps_other_keys_and_a_second_link_writes_nothing(self):
        target = self.home / SETTINGS
        target.parent.mkdir(parents=True)
        target.write_text('{"model": "x", "theme": "light"}')
        target.chmod(0o600)
        self.cli("link")
        self.assertEqual(
            target.read_text(),
            '{\n  "model": "x",\n  "theme": "dark",\n  "packages": [\n    "a"\n  ],\n  "n": 1.5\n}\n',
        )
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        record = json.loads((self.state / "merged.json").read_text())
        self.assertEqual(
            record[SETTINGS], {"n": "1.5", "packages": '["a"]', "theme": '"dark"'}
        )
        count = len(self.journals())
        self.cli("link")
        self.assertEqual(len(self.journals()), count)

    def test_kconfig_merge_snapshot_and_a_hand_edit_is_kept_without_a_terminal(self):
        rc = self.home / RC
        rc.parent.mkdir(parents=True, exist_ok=True)
        rc.write_text("[General]\nColorScheme=Light\nMine = 1\n\n[Hand]\nx=y\n")
        self.cli("link")
        merged = "[General]\nColorScheme=Dark\nMine = 1\nFont=A\n\n[Hand]\nx=y\n"
        self.assertEqual(rc.read_text(), merged)
        self.assertEqual((self.state / "merged" / RC).read_text(), merged)

        rc.write_text(merged.replace("ColorScheme=Dark", "ColorScheme=Mine"))
        result = self.cli("link")
        self.assertIn(
            "warn: ~/.config/appsrc [General] ColorScheme was changed by hand (Mine)",
            result.stderr,
        )
        self.assertIn("ColorScheme=Mine", rc.read_text())

    def test_a_missing_target_is_created_by_the_first_link(self):
        self.cli("link")
        self.assertEqual(
            (self.home / RC).read_text(), "[General]\nColorScheme=Dark\nFont=A\n"
        )
        self.assertEqual((self.home / RC).stat().st_mode & 0o777, 0o644)
        self.assertTrue((self.home / SETTINGS).is_file())

    def test_a_link_or_a_non_object_target_is_refused_and_nothing_changes(self):
        (self.home / ".config").mkdir(exist_ok=True)
        (self.home / "real").write_text("")
        (self.home / RC).symlink_to("../real")
        result = self.cli("link", code=1)
        self.assertIn("is a link", result.stderr)
        self.assertFalse((self.state / "txn").exists())
        (self.home / RC).unlink()
        (self.home / SETTINGS).parent.mkdir()
        (self.home / SETTINGS).write_text("[1]")
        result = self.cli("link", code=1)
        self.assertIn("is not a JSON object", result.stderr)
        self.assertEqual((self.home / SETTINGS).read_text(), "[1]")
        self.assertFalse((self.home / RC).exists())

    def test_dry_run_plans_the_writes_and_changes_nothing(self):
        result = self.cli("link", "--dry-run")
        self.assertIn("plan: write ~/.config/appsrc", result.stderr)
        self.assertFalse((self.home / RC).exists())
        self.assertFalse(self.state.exists())

    def test_rolling_the_link_back_restores_the_merged_files(self):
        rc = self.home / RC
        rc.parent.mkdir(parents=True, exist_ok=True)
        rc.write_text("[General]\nColorScheme=Light\n")
        self.cli("link")
        (journal,) = self.journals()
        self.cli("txn", "rollback", journal["id"], "--yes")
        self.assertEqual(rc.read_text(), "[General]\nColorScheme=Light\n")
        self.assertFalse((self.home / SETTINGS).exists())
        self.assertFalse((self.state / "merged.json").exists())
        self.assertFalse((self.state / "merged").exists())

    def test_a_blocked_write_leaves_the_merged_files_alone(self):
        (self.state / "merged").parent.mkdir(parents=True)
        (self.state / "merged").write_text("in the way")
        self.cli("link", code=1)
        self.assertFalse((self.home / RC).exists())
        self.assertFalse((self.home / SETTINGS).exists())
        self.assertFalse((self.state / "merged.json").exists())

    def test_fallback_hooks_run_once_after_the_files(self):
        self.stub("bat")
        for name in ("one", "two"):
            emitter = self.module / "emit" / name
            emitter.mkdir(parents=True)
            (emitter / "emit.toml").write_text(
                f'[[output]]\npath = "{{{{ paths.generated }}}}/{name}"\ntemplate = "t"\n'
                'fallback = "plain"\n\n[[reload]]\nhook = "bat-cache"\n'
            )
            (emitter / "t").write_text("t\n")
            (emitter / "plain").write_text(f"{name}\n")
        (self.module / "module.json").write_text(
            '{"label":"App","description":"example","emit":["one","two"]}'
        )
        self.cli("link")
        self.assertEqual(self.calls.read_text(), "bat cache --build\n")
        self.assertEqual((self.state / "generated/two").read_text(), "two\n")
        self.cli("link")
        self.assertEqual(self.calls.read_text(), "bat cache --build\n")


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class RustParity(Sandboxed):
    """Rust and Python link the same machine to the same files and read each other's journals."""

    def tree(self):
        out = {}
        for path in sorted(self.home.rglob("*")):
            rel = path.relative_to(self.home)
            if (
                rel.parts[:4] == (".local", "state", "othala", "txn")
                or path.is_dir()
                or path.name == "othala.lock"
            ):
                continue
            out[str(rel)] = (
                os.readlink(path) if path.is_symlink() else path.read_bytes()
            )
        return out

    def rust(self, *args):
        assert RUST_BIN is not None
        return subprocess.run(
            [RUST_BIN, *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )

    def machine(self):
        rc = self.home / RC
        rc.parent.mkdir(parents=True, exist_ok=True)
        rc.write_text("[General]\nColorScheme=Light\nMine = 1\n")
        settings = self.home / SETTINGS
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text('{"model": "x", "theme": "light"}')

    def test_both_write_the_same_files_and_a_second_run_is_a_noop(self):
        self.machine()
        before = self.tree()
        self.rust("link")
        wanted = self.tree()
        self.rust("txn", "rollback", self.journals()[-1]["id"], "--yes")
        self.assertEqual(self.tree(), before)
        shutil.rmtree(self.state / "txn")
        self.cli("link")
        self.assertEqual(self.tree(), wanted)
        count = len(self.journals())
        self.cli("link")
        self.rust("link")
        self.assertEqual((len(self.journals()), self.tree()), (count, wanted))

    def test_each_rolls_back_the_other_side(self):
        self.machine()
        before = self.tree()
        self.cli("link")
        self.rust("txn", "show", self.journals()[-1]["id"])
        self.rust("txn", "rollback", self.journals()[-1]["id"], "--yes")
        self.assertEqual(self.tree(), before)
        shutil.rmtree(self.state / "txn")
        self.rust("link")
        self.cli("txn", "rollback", self.journals()[-1]["id"], "--yes")
        self.assertEqual(self.tree(), before)


class MergePlan(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        repo = self.root / "repo"
        module = repo / "modules/tools/app"
        (module / "merge/.config").mkdir(parents=True)
        (module / "module.json").write_text('{"label":"App","description":"example"}')
        (module / "merge" / RC).write_text("[General]\nColorScheme=Dark\nFont=A\n")
        self.local = self.home / ".config/othala/local.toml"
        self.local.parent.mkdir(parents=True)
        self.local.write_text('[modules]\nenabled = ["app"]\n')
        # An explicit environment: the XDG variables of whoever runs the tests stay out.
        self.paths = Paths.from_env({"HOME": str(self.home), "OTHALA_ROOT": str(repo)})
        self.assertTrue(self.paths.state.startswith(str(self.root)))
        self.rc = self.home / RC
        self.rc.parent.mkdir(parents=True, exist_ok=True)

    def apply(self, plan):
        txn.run(self.paths, "link", "test", plan.ops())

    def edited(self):
        self.apply(merge.plan(self.paths, ["app"], lambda _: "keep"))
        self.rc.write_text("[General]\nColorScheme=Mine\nFont=A\n")

    def test_a_hand_edit_is_asked_about_and_taken_or_kept(self):
        self.edited()
        asked = []

        def keep(edit):
            asked.append(edit)
            return "keep"

        plan = merge.plan(self.paths, ["app"], keep)
        self.assertEqual(plan.files, [])
        (edit,) = asked
        self.assertEqual(
            (edit.key, edit.yours, edit.ours), ("[General] ColorScheme", "Mine", "Dark")
        )
        self.apply(merge.plan(self.paths, ["app"], lambda _: "take"))
        self.assertEqual(self.rc.read_text(), "[General]\nColorScheme=Dark\nFont=A\n")
        self.assertEqual(merge.plan(self.paths, ["app"], keep).edits, [])

    def test_a_key_kept_always_goes_to_local_toml_and_is_not_asked_again(self):
        self.edited()
        self.apply(merge.plan(self.paths, ["app"], lambda _: "always"))
        self.assertEqual(
            self.local.read_text(),
            '[modules]\nenabled = ["app"]\n\n[merge.keep]\n'
            '".config/appsrc" = ["[General] ColorScheme"]\n',
        )
        self.assertEqual(self.rc.read_text(), "[General]\nColorScheme=Mine\nFont=A\n")
        fragment = self.root / "repo/modules/tools/app/merge" / RC
        fragment.write_text("[General]\nColorScheme=Other\nFont=B\n")
        plan = merge.plan(self.paths, ["app"], lambda _: self.fail("asked again"))
        self.assertEqual(plan.edits, [])
        self.apply(plan)
        self.assertEqual(self.rc.read_text(), "[General]\nColorScheme=Mine\nFont=B\n")

    def test_a_removed_key_is_a_hand_edit(self):
        self.edited()
        self.rc.write_text("[General]\nFont=A\n")
        plan = merge.plan(self.paths, ["app"], lambda _: "keep")
        self.assertIsNone(plan.edits[0].yours)

    def test_a_json_key_is_compared_as_json(self):
        fragment = self.root / "repo/modules/tools/app/merge/.config/a.json"
        fragment.write_text('{"theme": "dark", "packages": ["a"]}')
        self.apply(merge.plan(self.paths, ["app"], lambda _: "keep"))
        target = self.home / ".config/a.json"
        target.write_text('{\n "theme": "dark",\n "packages": ["a", "b"]\n}\n')
        plan = merge.plan(self.paths, ["app"], lambda _: "keep")
        self.assertEqual(
            [(e.key, e.yours) for e in plan.edits], [("packages", '["a","b"]')]
        )


if __name__ == "__main__":
    unittest.main()
