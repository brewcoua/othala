import json
import shutil
import tempfile
import unittest
from pathlib import Path

import inproc
from test_merge_prompt import DOWN, ENTER, ESC, in_terminal
from twin import PYTHON, Side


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
            "PATH": str(self.root / "bin"),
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
        result = inproc.run(args, env=self.env, cwd=self.root)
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

    def test_list_and_show_take_colour_when_forced_even_piped(self):
        self.local.write_text('[modules]\nenabled = ["editor"]\n')
        del self.env["NO_COLOR"]
        self.env["TERM"] = "xterm"
        self.assertNotIn("\x1b[", self.cli("module", "list").stdout)
        listed = self.cli("--color=always", "module", "list").stdout
        self.assertIn("\x1b[32m*\x1b[0m \x1b[1meditor\x1b[0m \x1b[2m(tools)", listed)
        shown = self.cli("module", "show", "editor", "--color=always").stdout
        self.assertIn("\x1b[1mstatus:\x1b[0m    \x1b[32menabled\x1b[0m\n", shown)

    def test_list_shows_each_dependency_across_layers(self):
        self.put_module("support")
        self.put_module(
            "desktop",
            layer="desktop",
            requires=["editor", "support"],
            install=[{"kind": "pkg", "arch": []}],
        )
        self.put_module("viewer", requires=["desktop"])
        self.local.write_text('[modules]\nenabled = ["editor", "support"]\n')

        self.assertEqual(
            self.cli("module", "list").stdout,
            ".\n"
            "├── * base (tools)  Base\n"
            "│   └── * editor (tools)  Editor\n"
            "│       └──   desktop (desktop)  Desktop (does not run on this machine)\n"
            "│           └──   viewer (tools)  Viewer (requires modules unavailable on this machine)\n"
            "└── * support (tools)  Support\n"
            "    └──   desktop (desktop)  Desktop (does not run on this machine) (shown above)\n",
        )

    def test_list_validates_disabled_modules_in_both_formats(self):
        self.local.write_text('[modules]\nenabled = ["base"]\n')
        cycle = self.put_module("cycle", requires=["cycle"])
        missing = self.put_module("orphan", requires=["nowhere"])
        for broken, message in (
            (cycle, "modules require each other in a cycle"),
            (missing, "no module named nowhere"),
        ):
            for flags in ((), ("--json",)):
                with self.subTest(message=message, flags=flags):
                    result = self.cli("module", "list", *flags, code=1)
                    self.assertIn(message, result.stderr)
            shutil.rmtree(broken)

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

    def test_remove_cascades_to_dependents_and_preserves_other_settings(self):
        self.put_module("support")
        self.put_module("viewer", requires=["editor", "support"])
        before = '# mine\npreset = "ember"\n\n[modules]\nenabled = ["support", "viewer"] # chosen\n'
        self.local.write_text(before)

        preview = self.cli("module", "rm", "base", "--dry-run")
        self.assertIn("also disabling editor, which requires base", preview.stderr)
        self.assertIn("also disabling viewer, which requires editor", preview.stderr)
        self.assertEqual(self.local.read_text(), before)
        self.assertFalse(self.state.exists())

        result = self.cli("module", "rm", "base")
        lines = [line for line in result.stderr.splitlines() if "packages stay" in line]
        self.assertEqual(
            lines,
            [
                f"info: disabled {name}; its packages stay installed"
                for name in ("viewer", "editor", "base")
            ],
        )
        self.assertEqual(
            self.local.read_text(),
            before.replace('["support", "viewer"]', '["support"]'),
        )

    def test_terminal_picks_modules_when_names_are_omitted(self):
        self.put_module(
            "desktop", layer="desktop", install=[{"kind": "pkg", "arch": []}]
        )
        self.put_module("viewer", requires=["desktop"])
        side = Side(self, "python", PYTHON, os_id="arch")
        shutil.copytree(self.repo, side.repo)
        local = ".config/othala/local.toml"
        side.write(local, "[modules]\nenabled = []\n")

        code, out = in_terminal(side, [DOWN, b" ", ENTER], ("module", "add"))
        self.assertEqual(code, 0, out)
        self.assertIn(b"which modules should be enabled?", out)
        self.assertNotIn(b"desktop", out)
        self.assertNotIn(b"viewer", out)
        self.assertEqual(
            (side.home / local).read_text(), '[modules]\nenabled = ["base", "editor"]\n'
        )

        code, out = in_terminal(side, [b" ", ENTER], ("module", "rm"))
        self.assertEqual(code, 0, out)
        self.assertIn(b"which modules should be disabled?", out)
        self.assertEqual((side.home / local).read_text(), "[modules]\nenabled = []\n")

    def test_terminal_module_picker_can_cancel_or_select_nothing(self):
        side = Side(self, "python", PYTHON, os_id="arch")
        shutil.copytree(self.repo, side.repo)
        local = ".config/othala/local.toml"
        before = '[modules]\nenabled = ["base"]\n'
        side.write(local, before)
        for key, expected_code in ((ESC, 1), (ENTER, 0)):
            for verb in ("add", "rm"):
                with self.subTest(key=key, verb=verb):
                    code, out = in_terminal(side, [key], ("module", verb))
                    self.assertEqual(code, expected_code, out)
                    self.assertIn(b"which modules should be", out)
                    self.assertEqual((side.home / local).read_text(), before)
                    self.assertFalse(side.state.exists())

    def test_names_and_noninteractive_flags_skip_the_module_picker(self):
        side = Side(self, "python", PYTHON, os_id="arch")
        shutil.copytree(self.repo, side.repo)
        side.write(".config/othala/local.toml", '[modules]\nenabled = ["base"]\n')
        for verb, name in (("add", "editor"), ("rm", "base")):
            for flags, ci, expected_code in (
                ((name, "--dry-run"), False, 0),
                (("--no-input",), False, 2),
                (("--yes",), False, 2),
                ((), True, 2),
            ):
                with self.subTest(verb=verb, flags=flags, ci=ci):
                    code, out = in_terminal(side, [], ("module", verb, *flags), ci=ci)
                    self.assertEqual(code, expected_code, out)
                    self.assertNotIn(b"which modules should be", out)
            self.cli("module", verb, code=2)
        self.assertFalse(side.state.exists())
        self.assertFalse(self.state.exists())

    def test_setup_shows_required_modules_and_hides_unavailable_dependents(self):
        self.put_module(
            "desktop", layer="desktop", install=[{"kind": "pkg", "arch": []}]
        )
        self.put_module("viewer", requires=["desktop"])
        side = Side(self, "python", PYTHON, os_id="arch")
        shutil.copytree(self.repo, side.repo)
        local = ".config/othala/local.toml"
        before = '[modules]\nenabled = ["base", "editor"]\n'
        side.write(local, before)

        code, out = in_terminal(side, [b" ", ENTER], ("setup", "--only", "modules"))
        self.assertEqual(code, 0, out)
        self.assertNotIn(b"desktop", out)
        self.assertNotIn(b"viewer", out)
        self.assertIn(b"still needed by the selected modules: base", out)
        self.assertEqual((side.home / local).read_text(), before)

    def test_add_validates_every_module_before_writing(self):
        self.put_module(
            "desktop", layer="desktop", install=[{"kind": "pkg", "arch": []}]
        )
        self.put_module("viewer", requires=["desktop"])
        for enabled, requested in (
            ("[]", "desktop"),
            ('["desktop"]', "viewer"),
        ):
            with self.subTest(enabled=enabled, requested=requested):
                before = f"[modules]\nenabled = {enabled}\n"
                self.local.write_text(before)
                result = self.cli("module", "add", "editor", requested, code=1)
                self.assertIn(
                    "the desktop layer, which does not run on this machine",
                    result.stderr,
                )
                self.assertEqual(self.local.read_text(), before)
                self.assertFalse(list((self.state / "txn").glob("*.json")))

    def test_first_remove_starts_from_the_default_list(self):
        self.cli("module", "rm", "editor")
        text = self.local.read_text()
        self.assertTrue(text.startswith("# othala machine configuration"))
        self.assertTrue(text.endswith('\n[modules]\nenabled = ["base"]\n'))

    def test_module_options_add_show_link_and_rm(self):
        nb = self.put_module(
            "netbird",
            system_service="netbird@main.service",
            system_env={
                "file": "default/netbird",
                "env": {"NB_ENABLE_PQ_MLKEM": "true"},
            },
            options={
                "gui": {
                    "label": "Desktop tray GUI",
                    "default": False,
                    "service": "netbird-ui.service",
                },
                "ssh": {
                    "label": "Built-in SSH server",
                    "default": True,
                    "system_env": {"NB_ALLOW_SERVER_SSH": "true"},
                },
            },
        )
        gui_file = nb / "options/gui/home/.config/systemd/user/netbird-ui.service"
        gui_file.parent.mkdir(parents=True)
        gui_file.write_text("[Unit]\nDescription=NetBird UI\n")
        systemctl = self.root / "bin/systemctl"
        systemctl.write_text(
            '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$HOME/systemctl.log"\n'
        )
        systemctl.chmod(0o755)
        self.local.write_text('[modules]\nenabled = ["base"]\n')

        # Non-interactive add takes defaults (ssh=on, gui=off).
        res = self.cli("module", "add", "netbird")
        self.assertIn(
            "run othala system to apply netbird's system configuration", res.stderr
        )
        self.assertIn('[modules.options]\nnetbird = ["ssh"]\n', self.local.read_text())
        self.assertFalse(
            (self.home / ".config/systemd/user/netbird-ui.service").exists()
        )
        shown = self.cli("module", "show", "netbird").stdout
        self.assertIn("system:    netbird@main.service\n", shown)
        self.assertIn(
            "env:       /etc/default/netbird (NB_ENABLE_PQ_MLKEM=true)\n", shown
        )
        self.assertIn("  gui [off]  Desktop tray GUI\n", shown)
        self.assertIn("  ssh [on]  Built-in SSH server\n", shown)

        # Remove cleans [modules.options] netbird.
        self.cli("module", "rm", "netbird")
        self.assertNotIn("netbird", self.local.read_text())

        # Interactive terminal add selects gui (first item) and keeps ssh (default ticked).
        side = Side(self, "python", PYTHON, os_id="arch")
        shutil.copytree(self.repo, side.repo)
        side.write(".config/othala/local.toml", '[modules]\nenabled = ["base"]\n')
        code, out = in_terminal(side, [b" ", ENTER], ("module", "add", "netbird"))
        self.assertEqual(code, 0, out)
        self.assertIn(b"options for netbird?", out)
        self.assertIn(
            'netbird = ["gui", "ssh"]\n',
            (side.home / ".config/othala/local.toml").read_text(),
        )
        self.assertTrue(
            (side.home / ".config/systemd/user/netbird-ui.service").is_symlink()
        )
        self.assertIn("systemctl --user enable --now netbird-ui.service", side.calls())

        # Removing unlinks option home and stops the option user service.
        code, out = in_terminal(side, [], ("module", "rm", "netbird"))
        self.assertEqual(code, 0, out)
        self.assertFalse(
            (side.home / ".config/systemd/user/netbird-ui.service").exists()
        )
        self.assertIn("systemctl --user disable --now netbird-ui.service", side.calls())
        self.assertNotIn(
            "netbird", (side.home / ".config/othala/local.toml").read_text()
        )

        # Interactive setup prompts for options once before the summary confirmation.
        code, out = in_terminal(
            side,
            [DOWN, DOWN, b" ", ENTER, b" ", ENTER, ENTER],
            ("setup", "--only", "modules"),
        )
        self.assertEqual(code, 0, out)
        self.assertIn(b"options for netbird?", out)
        self.assertIn(b"go ahead?", out)
        self.assertIn(b"options   gui, ssh", out)
        self.assertIn(
            'netbird = ["gui", "ssh"]\n',
            (side.home / ".config/othala/local.toml").read_text(),
        )


if __name__ == "__main__":
    unittest.main()
