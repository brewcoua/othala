import json
import os
import tempfile
import unittest
from pathlib import Path

import inproc

from othala.kde import capture, kconfig
from othala.link import merge
from othala.paths import Paths
from othala.txn import engine as txn
from othala.txn.engine import JournalStore

RC = ".config/appsrc"
SETTINGS = ".config/app/settings.json"


class Sandboxed(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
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

    def cli(self, *args, code=0):
        result = inproc.run(args, env=self.env, cwd=self.root)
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

    def test_toml_merge_keeps_comments_and_other_tables_and_a_hand_edit_is_kept(self):
        rel = ".app/config.toml"
        self.fragment(
            rel,
            'model = "gpt"\napproval_policy = "on-request"\n\n[features]\ncode_mode = false\n',
        )
        target = self.home / rel
        target.parent.mkdir(parents=True)
        target.write_text(
            '# mine\nmodel = "old"\nseen = 1979-05-27\n\n[projects."/a"]\ntrust_level = "trusted"\n'
        )
        self.cli("link")
        self.assertEqual(
            target.read_text(),
            '# mine\nmodel = "gpt"\nseen = 1979-05-27\napproval_policy = "on-request"\n\n'
            '[projects."/a"]\ntrust_level = "trusted"\n\n[features]\ncode_mode = false\n',
        )
        record = json.loads((self.state / "merged.json").read_text())
        self.assertEqual(record[rel]["features.code_mode"], "false")
        count = len(self.journals())
        self.cli("link")
        self.assertEqual(len(self.journals()), count)

        target.write_text(target.read_text().replace('"gpt"', '"mine"'))
        result = self.cli("link")
        self.assertIn("model was changed by hand", result.stderr)
        self.assertIn('model = "mine"', target.read_text())

    def test_objects_merge_deeply_and_keep_what_the_program_wrote_beside_them(self):
        rel = ".app/config.json"
        self.fragment(
            rel,
            json.dumps(
                {
                    "daemon": {"listen": "127.0.0.1:6767", "mcp": {"enabled": True}},
                    "models": {"a/b.c": {"reserve": 7}},
                    "list": [1, 2],
                }
            ),
        )
        target = self.home / rel
        target.parent.mkdir(parents=True)
        target.write_text(
            json.dumps(
                {
                    "daemon": {"password": "hash", "listen": "0.0.0.0:1", "mcp": 3},
                    "list": [9],
                }
            )
        )
        self.cli("link")
        self.assertEqual(
            json.loads(target.read_text()),
            {
                "daemon": {
                    "password": "hash",
                    "listen": "127.0.0.1:6767",
                    "mcp": {"enabled": True},
                },
                "list": [1, 2],
                "models": {"a/b.c": {"reserve": 7}},
            },
        )
        record = json.loads((self.state / "merged.json").read_text())
        self.assertEqual(
            sorted(record[rel]),
            [
                '["models","a/b.c","reserve"]',
                "daemon.listen",
                "daemon.mcp.enabled",
                "list",
            ],
        )
        doc = json.loads(target.read_text())
        doc["daemon"]["password"] = "changed by the program"
        target.write_text(json.dumps(doc))
        result = self.cli("link")
        self.assertNotIn("changed by hand", result.stderr)

    def test_a_toml_target_that_does_not_parse_is_refused(self):
        rel = ".app/config.toml"
        self.fragment(rel, 'model = "gpt"\n')
        (self.home / rel).parent.mkdir(parents=True)
        (self.home / rel).write_text("model = \n")
        result = self.cli("link", code=1)
        self.assertIn("is not TOML", result.stderr)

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

    def test_kglobalshortcutsrc_ignores_shortcut_list_order(self):
        fragment = self.root / "repo/modules/tools/app/merge" / kconfig.SHORTCUTS
        fragment.write_text(
            "[kwin]\n"
            r"Window Close=Meta+Q\tAlt+F4,Alt+F4,Close Window" + "\n"
            r"Comma=Meta+\,\tMeta+.,none,Comma" + "\n"
            "[services][org.kde.krunner.desktop]\n"
            r"_launch=Meta+Return\tAlt+Space\tSearch" + "\n"
        )
        self.apply(merge.plan(self.paths, ["app"], lambda _: "keep"))

        live = self.home / kconfig.SHORTCUTS
        reordered = (
            "[kwin]\n"
            r"Window Close=Alt+F4\tMeta+Q,Alt+F4,Close Window" + "\n"
            r"Comma=Meta+.\tMeta+\,,none,Comma" + "\n"
            r"Unmanaged=Meta+B\tMeta+A,Meta+A\tMeta+B,Same Default" + "\n"
            "[services][org.kde.krunner.desktop]\n"
            r"_launch=Search\tAlt+Space\tMeta+Return" + "\n"
        )
        live.write_text(reordered)

        # Reordering alone is neither a hand edit nor a pending rewrite.
        plan = merge.plan(self.paths, ["app"], lambda _: self.fail("asked on reorder"))
        self.assertEqual(plan.edits, [])
        self.assertEqual(plan.files, [])
        self.assertIsNone(plan.record)
        self.assertEqual(capture.capture(self.paths), "")

        # A module update still applies cleanly over a reordered live value.
        fragment.write_text(
            "[kwin]\n"
            r"Window Close=Meta+W\tAlt+F4,Alt+F4,Close Window" + "\n"
            r"Comma=Meta+\,\tMeta+.,none,Comma" + "\n"
            "[services][org.kde.krunner.desktop]\n"
            r"_launch=Meta+Return\tAlt+Space\tSearch" + "\n"
        )
        plan = merge.plan(self.paths, ["app"], lambda _: self.fail("asked on update"))
        self.assertEqual(plan.edits, [])
        self.assertEqual(len(plan.files), 1)
        self.apply(plan)
        self.assertIn(
            r"Window Close=Meta+W\tAlt+F4,Alt+F4,Close Window", live.read_text()
        )

        # An actual binding change still prompts as a hand edit and shows up in capture.
        live.write_text(
            live.read_text().replace(
                r"Window Close=Meta+W\tAlt+F4,Alt+F4,Close Window",
                r"Window Close=Meta+X\tAlt+F4,Alt+F4,Close Window",
            )
        )
        plan = merge.plan(self.paths, ["app"], lambda _: "keep")
        self.assertEqual([e.key for e in plan.edits], ["[kwin] Window Close"])
        self.assertIn(
            r"Window Close=Meta+X\tAlt+F4,Alt+F4,Close Window",
            capture.capture(self.paths),
        )

    def test_other_kconfig_files_still_compare_values_verbatim(self):
        fragment = self.root / "repo/modules/tools/app/merge" / RC
        fragment.write_text("[General]\n" + r"Order=A\tB,A,Order" + "\n")
        self.apply(merge.plan(self.paths, ["app"], lambda _: "keep"))
        self.rc.write_text("[General]\n" + r"Order=B\tA,A,Order" + "\n")
        plan = merge.plan(self.paths, ["app"], lambda _: "keep")
        self.assertEqual([e.key for e in plan.edits], ["[General] Order"])


if __name__ == "__main__":
    unittest.main()
