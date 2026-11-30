"""Exercise the Python theme commands through their CLI entry point."""

import json
import os
import shutil
import socket
import sys
import unittest
from pathlib import Path

import cli_parity
from PIL import Image
from test_render_parity import RUST, STUBS, catalogue_without_thumbnails


@unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
class CliThemeTests(unittest.TestCase):
    def setUp(self):
        self.case = cli_parity.CliParity()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.case.launcher = [sys.executable, "-m", "othala"]
        self.case.env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
        self.bin = self.case.sandbox / "bin"
        self.case.env["PATH"] = str(self.bin)
        self.home = self.case.home
        self.state = self.home / ".local/state/othala"
        self.local = self.home / ".config/othala/local.toml"
        self.output = self.state / "generated/foot.ini"

    def test_preset_use_previews_then_applies_and_repeats_without_changes(self):
        before = self.case.sandbox_contents()
        self.case.cli("--dry-run", "preset", "use", "ember")
        preview = self.case.cli("preset", "use", "ember", "--dry-run")
        self.assertEqual(preview.stdout, "")
        self.assertIn(
            "plan: write ~/.local/state/othala/generated/foot.ini", preview.stderr
        )
        self.assertIn("info: would apply preset ember", preview.stderr)
        self.assertEqual(self.case.sandbox_contents(), before)
        applied = self.case.cli("preset", "use", "ember")
        self.assertEqual(applied.stdout, "")
        self.assertIn("info: preset ember applied", applied.stderr)
        self.assertTrue(self.output.is_file())
        after = self.case.sandbox_contents()
        self.case.cli("preset", "use", "ember")
        self.assertEqual(self.case.sandbox_contents(), after)

    def test_emit_requires_an_active_theme(self):
        before = self.case.sandbox_contents()
        emit = self.case.cli("emit", "foot", code=1)
        self.assertEqual(emit.stdout, "")
        self.assertIn("no preset is active, so there is nothing to render", emit.stderr)
        self.assertEqual(self.case.sandbox_contents(), before)

    def test_emit_dry_run_then_repairs_output_and_repeats_without_changes(self):
        self.case.cli("preset", "use", "ember")
        expected = self.output.read_bytes()
        self.output.write_bytes(b"before\n")
        self.output.chmod(0o600)
        before = self.case.sandbox_contents()
        dry_run = self.case.cli("emit", "foot", "--dry-run")
        self.assertIn(
            "plan: write ~/.local/state/othala/generated/foot.ini", dry_run.stderr
        )
        self.assertEqual(self.case.sandbox_contents(), before)
        self.case.cli("emit", "foot")
        self.assertEqual(self.output.read_bytes(), expected)
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o644)
        after = self.case.sandbox_contents()
        self.case.cli("emit", "foot")
        self.assertEqual(self.case.sandbox_contents(), after)

    def test_preset_use_lays_the_wallpaper_out_on_each_monitor(self):
        preset = self.case.checkout / "presets/ember/preset.json"
        spec = json.loads(preset.read_bytes())
        spec["wallpaper_mode"] = "split"
        preset.write_text(json.dumps(spec))
        monitors = [
            {
                "name": name,
                "connected": True,
                "enabled": True,
                "priority": i + 1,
                "pos": {"x": 1920 * i, "y": 0},
                "scale": 1,
                "rotation": 1,
                "currentModeId": "",
                "size": {"width": 1920, "height": 1080},
                "modes": [],
            }
            for i, name in enumerate(("DP-1", "DP-2"))
        ]
        doctor = self.bin / "kscreen-doctor"
        doctor.write_text(
            f"#!/bin/sh\nprintf '%s\\n' '{json.dumps({'outputs': monitors})}'\n"
        )
        doctor.chmod(0o755)
        asset = self.home / ".local/share/wallpapers" / spec["wallpaper"]
        (asset / "contents/images").mkdir(parents=True)
        image = asset / "contents/images/1x1.png"
        Image.new("RGB", (4, 4), (200, 30, 30)).save(image)
        self.case.cli("preset", "use", "ember")
        state = json.loads((self.state / "theme.json").read_text())
        self.assertEqual(state["wallpaper"]["mode"], "split")
        self.assertEqual(state["wallpaper"]["path"], str(image))
        # Under the preset's own split nothing is laid out until the override asks.
        self.assertEqual(state["wallpaper"]["screens"], {})
        self.case.cli("theme", "set", "wallpaper_mode", "split")
        state = json.loads((self.state / "theme.json").read_text())
        self.assertEqual(
            state["wallpaper"]["screens"], {"DP-1": str(image), "DP-2": str(image)}
        )
        catalogue = json.loads((self.state / "themes.json").read_text())
        (found,) = [w for w in catalogue["wallpapers"] if w["id"] == spec["wallpaper"]]
        self.assertEqual(found["path"], str(image))
        self.assertNotIn("thumb", found)
        self.assertNotIn("thumb", catalogue["presets"][0]["wallpaper"])
        self.assertEqual(found["colors"], ["#c81e1e"])
        self.assertEqual(found["color_names"], ["red"])
        self.assertFalse((self.home / ".cache/othala/thumbs").exists())

    def test_index_replaces_an_old_catalogue_without_touching_its_thumbnail(self):
        wallpaper = "wallhaven-ml96zk"
        image = (
            self.home / f".local/share/wallpapers/{wallpaper}/contents/images/4x8.png"
        )
        image.parent.mkdir(parents=True)
        original = Image.new("RGB", (4, 8), (200, 30, 30))
        original.paste((30, 80, 220), (0, 2, 4, 6))
        original.save(image)
        thumb = self.home / f".cache/othala/thumbs/{wallpaper}.png"
        thumb.parent.mkdir(parents=True)
        Image.new("RGB", (4, 4), (40, 170, 60)).save(thumb)
        os.utime(thumb, ns=(1, 1))
        previous = thumb.read_bytes()
        self.state.mkdir(parents=True)
        index = self.state / "themes.json"
        index.write_text(
            json.dumps(
                {"schema": 2, "wallpapers": [{"id": wallpaper, "thumb": str(thumb)}]}
            )
        )
        self.case.cli("theme", "index")
        (listed,) = json.loads(index.read_text())["wallpapers"]
        self.assertNotIn("thumb", listed)
        self.assertEqual(listed["path"], str(image))
        self.assertEqual(listed["colors"], ["#c81e1e", "#1e50dc"])
        self.assertEqual(listed["color_names"], ["red", "blue"])
        self.assertEqual(list(thumb.parent.iterdir()), [thumb])
        self.assertEqual(thumb.stat().st_mtime_ns, 1)
        self.assertEqual(thumb.read_bytes(), previous)

    @unittest.skipUnless(RUST.is_file(), "needs the Rust binary for apply parity")
    def test_new_preset_key_lands_where_rust_puts_it(self):
        python = self.case.launcher
        for text in (
            '[modules]\nenabled = ["foot"]\n',
            '# hi\n[modules]\nenabled = ["foot"]\n',
            '# hi\n\n[modules]\nenabled = ["foot"]\n',
            'foo = 1\n[modules]\nenabled = ["foot"]\n',
        ):
            written = []
            for launcher in (python, [str(RUST)]):
                shutil.rmtree(self.state, ignore_errors=True)
                self.local.write_text(text)
                self.case.launcher = launcher
                self.case.cli("preset", "use", "ember")
                written.append(self.local.read_text())
            self.assertEqual(*written)

    def home_tree(self, *, ignore_stamps: bool = False):
        stamps = []
        if ignore_stamps:
            for name, key in (
                ("theme.json", "applied_at"),
                ("themes.json", "generated_at"),
            ):
                stamps.append(
                    json.loads((self.state / name).read_bytes())[key].encode()
                )
        tree = {}
        for path in self.home.rglob("*"):
            if path == self.state / "othala.lock" or path.is_relative_to(
                self.state / "txn"
            ):
                continue
            if path.is_symlink():
                content = os.readlink(path)
            elif path.is_dir():
                content = None
            else:
                content = path.read_bytes()
                for stamp in stamps:
                    content = content.replace(stamp, b"TIMESTAMP")
            tree[path.relative_to(self.home)] = (path.lstat().st_mode, content)
        return tree

    @unittest.skipUnless(RUST.is_file(), "needs the Rust binary for apply parity")
    def test_saved_preset_applies_in_rust_order_with_rust_hook_argv_and_recovery(self):
        self.state.mkdir(parents=True)
        self.local.write_text(
            '# mine\ntheme = "nocturne" # old\n\n'
            '[modules]\nenabled = ["starship", "foot"]\n\n'
            "[overrides.shape]\nradius = 17 # keep the comment\n"
        )
        kdeglobals = self.home / ".config/kdeglobals"
        kdeglobals.write_text(
            "[Icons]\nColorScheme=Wrong\n[General]\nColorScheme=Othala\n"
        )
        wallpaper = self.case.sandbox / "my wallpaper.png"
        wallpaper.touch()
        saved = self.local.parent / "presets/weekend.toml"
        saved.parent.mkdir()
        saved.write_text(
            f'preset = "ember"\nwallpaper = "{wallpaper}"\n\n[overrides.shape]\nradius = 8\n'
        )
        spec = self.case.checkout / "modules/tools/foot/emit/foot/emit.toml"
        with spec.open("a") as emit:
            for kind in (
                "tmux",
                "nvim",
                "gsettings",
                "bat-cache",
                "makoctl",
                "signal",
                "kwin-reconfigure",
                "plasma-colorscheme",
                "plasma-wallpaper",
            ):
                emit.write(f'\n[[reload]]\nhook = "{kind}"\n')
                if kind == "signal":
                    emit.write('process = "waybar"\nsignal = "USR2"\n')
        runtime = self.case.sandbox / "run"
        self.case.env["USER"] = "fixture"
        tmux = runtime / f"tmux-{os.getuid()}"
        nvim = runtime / "nvim.fixture/other"
        tmux.mkdir()
        nvim.mkdir(parents=True)
        tmux_sockets = (tmux / "a", tmux / "z")
        nvim_sockets = (runtime / "nvim.1.0", nvim / "0")
        for path in (*reversed(tmux_sockets), *nvim_sockets):
            sock = self.enterContext(socket.socket(socket.AF_UNIX))
            sock.bind(str(path))

        hook_log = self.case.sandbox / "hooks"
        self.case.env["OTHALA_TEST_HOOK_LOG"] = str(hook_log)
        self.case.env["TEST_DO_NOT_INHERIT"] = "sentinel"
        for name in (*STUBS, "pgrep"):
            stub = self.bin / name
            stub.write_text(
                f"""#!{sys.executable}
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
assert "TEST_DO_NOT_INHERIT" not in os.environ
if name != "pgrep":
    assert Path({str(self.output)!r}).is_file()
    assert Path({str(self.state / "themes.json")!r}).is_file()
with open(os.environ["OTHALA_TEST_HOOK_LOG"], "a") as log:
    print(json.dumps([name, *sys.argv[1:]]), file=log)
sys.exit(1 if name == "tmux" and sys.argv[2].endswith("/z") else 0)
"""
            )
            stub.chmod(0o755)

        python, rust = self.case.launcher, [str(RUST)]
        before = self.home_tree()
        expected_hooks = [
            ["pgrep", "-x", name]
            for name in ("mako", "waybar", "kwin_wayland", "plasmashell", "plasmashell")
        ] + [
            *[
                ["tmux", "-S", str(p), "source-file", str(self.output)]
                for p in tmux_sockets
            ],
            *[
                ["nvim", "--server", str(p), "--remote-expr", "execute('OthalaTheme')"]
                for p in nvim_sockets
            ],
            *[
                ["gsettings", "set", "org.gnome.desktop.interface", key, value]
                for key, value in (
                    ("color-scheme", "prefer-dark"),
                    ("gtk-theme", "Adwaita"),
                    ("icon-theme", "Papirus-Dark"),
                    ("font-name", "Inter 12"),
                )
            ],
            ["bat", "cache", "--build"],
            ["makoctl", "reload"],
            ["pkill", "-x", "-USR2", "waybar"],
            ["qdbus6", "org.kde.KWin", "/KWin", "reconfigure"],
            ["plasma-apply-colorscheme", "OthalaAlt"],
            ["plasma-apply-wallpaperimage", str(wallpaper)],
        ]
        results = []
        for apply, undo in ((rust, python), (python, rust)):
            self.case.launcher = apply
            self.case.cli("preset", "use", "weekend")
            self.assertEqual(
                [json.loads(line) for line in hook_log.read_text().splitlines()],
                expected_hooks,
            )
            rows = json.loads(self.case.cli("txn", "list", "--json").stdout)
            (txn_id,) = [row["id"] for row in rows if row["status"] == "committed"]
            actual = self.case.cli("txn", "show", txn_id, "--json")
            entries = json.loads(actual.stdout)["entries"]
            self.assertEqual(entries[0]["op"]["loc"]["rel"], "local.toml")
            self.assertEqual(entries[1]["op"]["loc"]["rel"], "theme.json")
            self.assertEqual(entries[4]["op"]["loc"]["rel"], "themes.json")
            self.assertEqual(entries[5]["note"], "1 of 2")
            self.assertEqual(entries[6]["note"], "2 of 2")
            ops = [
                (
                    {key: value for key, value in e["op"].items() if key != "sha256"},
                    e["what"],
                    e["status"],
                )
                for e in entries
            ]
            tree = self.home_tree(ignore_stamps=True)
            key = (self.state / "themes.json").relative_to(self.home)
            mode, contents = tree[key]
            assert isinstance(contents, bytes)
            tree[key] = (mode, catalogue_without_thumbnails(contents))
            results.append((tree, ops))
            after = self.home_tree()
            self.case.cli("preset", "use", "weekend")
            self.assertEqual(self.home_tree(), after)
            self.assertEqual(
                json.loads(self.case.cli("txn", "list", "--json").stdout), rows
            )
            self.case.launcher = undo
            other = self.case.cli("txn", "show", txn_id, "--json")
            self.assertEqual(json.loads(other.stdout), json.loads(actual.stdout))
            self.case.cli("--yes", "txn", "rollback", txn_id)
            self.assertEqual(self.home_tree(), before)
            self.assertEqual(
                [json.loads(line) for line in hook_log.read_text().splitlines()],
                expected_hooks,
            )
            hook_log.unlink()
        self.assertEqual(*results)

    @unittest.skipUnless(RUST.is_file(), "needs the Rust binary for emit parity")
    def test_explicit_emit_reloads_unchanged_output_like_rust(self):
        self.case.cli("preset", "use", "ember")
        spec = self.case.checkout / "modules/tools/foot/emit/foot/emit.toml"
        with spec.open("a") as emit:
            emit.write('\n[[reload]]\nhook = "bat-cache"\n')
        hook_log = self.case.sandbox / "hooks"
        self.case.env["OTHALA_TEST_HOOK_LOG"] = str(hook_log)
        bat = self.bin / "bat"
        bat.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$OTHALA_TEST_HOOK_LOG"\n')
        bat.chmod(0o755)
        before = self.home_tree()
        python = self.case.launcher
        previews = []
        for launcher in (python, [str(RUST)]):
            self.case.launcher = launcher
            dry = self.case.cli("emit", "foot", "--dry-run")
            previews.append(dry.stderr)
            self.assertEqual(self.home_tree(), before)
            self.assertFalse(hook_log.exists())
            rows = json.loads(self.case.cli("txn", "list", "--json").stdout)
            self.case.cli("emit", "foot")
            self.assertEqual(self.home_tree(), before)
            self.assertEqual(hook_log.read_text(), "cache\n--build\n")
            hook_log.unlink()
            after = json.loads(self.case.cli("txn", "list", "--json").stdout)
            (record,) = [row for row in after if row not in rows]
            self.assertEqual(
                (record["scope"], record["ok"], record["skipped"]), ("emit", 1, 1)
            )
        self.assertEqual(*previews)

    @unittest.skipUnless(RUST.is_file(), "needs the Rust binary to apply a theme")
    def test_emit_stdout_reads_active_state_without_writing(self):
        python = self.case.launcher
        self.case.launcher = [str(RUST)]
        self.case.cli("preset", "use", "ember")
        expected = self.case.cli("emit", "foot", "--stdout")
        before = self.case.sandbox_contents()
        self.case.launcher = python

        self.assertTrue(expected.stdout)
        self.assertEqual(
            self.case.cli("emit", "foot", "--stdout").stdout, expected.stdout
        )
        self.assertEqual(self.case.sandbox_contents(), before)
