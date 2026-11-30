import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.getuid() == 0, "theme commands require a non-root user")
class ThemeReadTests(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = sandbox / "checkout"
        shutil.copytree(CLI / "tests/fixtures/config", self.root)
        self.config = sandbox / "config/othala"
        self.state = sandbox / "state/othala"
        self.data = sandbox / "data/othala"
        self.home = sandbox / "home"
        self.home.mkdir()
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.root),
            "XDG_CONFIG_HOME": str(self.config.parent),
            "XDG_STATE_HOME": str(self.state.parent),
            "XDG_DATA_HOME": str(self.data.parent),
            "NO_COLOR": "1",
        }

    def run_cli(self, *args, code=0):
        oracle = os.environ.get("OTHALA_THEME_TEST_BINARY")
        command = [oracle] if oracle else [sys.executable, "-m", "othala"]
        result = subprocess.run(
            [*command, *args],
            cwd=CLI,
            env=self.env,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr.decode())
        if code == 0:
            self.assertEqual(result.stderr, b"")
        else:
            self.assertEqual(result.stdout, b"")
        return result

    def set_theme(self, text):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "theme.json").write_bytes(text)

    def test_theme_show_keeps_raw_bytes_and_accepts_older_state(self):
        self.assertEqual(
            self.run_cli("theme", "show", "--json", code=1).stderr,
            b"error: no preset is active; run othala preset use <name>\n",
        )
        self.assertFalse(self.state.exists())
        raw = b"{\r\n  invalid JSON\r\n}"
        self.set_theme(raw)
        self.assertEqual(self.run_cli("theme", "show", "--json").stdout, raw)
        self.assertIn(b"is not a theme state:", self.run_cli("theme", code=1).stderr)

        self.set_theme(
            json.dumps(
                {
                    "preset": "ember",
                    "name": "Émber",
                    "scheme": "ember-dark",
                    "variant": "dark",
                    "wallpaper": {"id": "wall", "override": False},
                    "colors": {
                        "primary": "#ff0066",
                        "ansi0": "#000000",
                        "base": "#222222",
                    },
                    "shape": {
                        "radius": 4,
                        "gap": 2,
                        "border": 0,
                        "blur": True,
                        "opacity": 1.0,
                    },
                    "fonts": {"ui": "Inter", "mono": "Iosevka", "size": 13},
                }
            ).encode()
        )
        expected = (
            "preset:    Émber (ember)\nscheme:    ember-dark [dark]\nwallpaper: wall\n"
            "shape:     radius 4 gap 2 border 0 blur true opacity 1.0\n"
            "fonts:     Inter / Iosevka 13\napplied:   \n"
            "colours:   primary=#ff0066 base=#222222\n"
        ).encode()
        self.assertEqual(self.run_cli("theme").stdout, expected)
        self.assertEqual(self.run_cli("theme", "--dry-run", "show").stdout, expected)

    def test_preset_list_merges_defaults_and_matches_a_saved_legacy_look(self):
        self.set_theme(b'{"preset":"ember","scheme":"ember-dark"}')
        (self.root / "presets/defaults.json").write_text('{"name":"Default"}')
        (self.root / "presets/ember/preset.json").write_text(
            '{"scheme":"ember-dark","wallpaper":"from-preset"}'
        )
        (self.config / "presets").mkdir(parents=True)
        (self.config / "local.toml").write_text(
            "[overrides]\nmatch_wallpaper = true\nwhen = 1979-05-27T07:32:00Z\n"
            "[overrides.shape]\nradius = 4\n"
        )
        (self.config / "presets/ember.toml").write_text(
            'theme = "ember"\n[overrides]\nwhen = 1979-05-27T07:32:00Z\n'
            "[overrides.shape]\nradius = 4\n"
        )
        (self.config / "presets/UPPER.toml").write_text("invalid TOML")
        presets = json.loads(self.run_cli("preset", "list", "--json").stdout)
        self.assertEqual(
            [row["preset"] for row in presets],
            ["daybreak", "ember", "nocturne", "ember"],
        )
        self.assertEqual(
            presets[1],
            {
                "preset": "ember",
                "shipped": True,
                "active": True,
                "name": "Default",
                "scheme": "ember-dark",
                "wallpaper": "from-preset",
            },
        )
        self.assertEqual(
            presets[-1],
            {
                "preset": "ember",
                "shipped": False,
                "active": True,
                "base": "ember",
                "wallpaper": None,
                "screens": {},
                "overrides": {"when": "1979-05-27T07:32:00Z", "shape": {"radius": 4}},
            },
        )
        self.assertTrue(
            self.run_cli("preset").stdout.endswith(
                b"* ember user     on ember         -\n"
            )
        )
        self.assertFalse(
            any(
                row["active"]
                for row in json.loads(self.run_cli("scheme", "list", "--json").stdout)
            )
        )

    def test_scheme_list_prefers_user_copy_and_does_not_resolve_colours(self):
        (self.config / "schemes").mkdir(parents=True)
        (self.config / "schemes/ember-dark.json").write_text(
            '{"name":"My Ember","variant":null,"roles":{"base":"missing-key"}}'
        )
        (self.config / "schemes/00.json").write_text('{"variant":""}')
        (self.config / "schemes/UPPER.json").write_text("garbage")
        rows = json.loads(self.run_cli("scheme", "list", "--json").stdout)
        self.assertEqual(
            [row["scheme"] for row in rows],
            ["00", "daybreak-light", "ember-dark", "nocturne-dark"],
        )
        self.assertEqual(
            rows[2],
            {
                "scheme": "ember-dark",
                "name": "My Ember",
                "variant": "dark",
                "description": None,
                "active": False,
                "user": True,
            },
        )
        self.assertEqual(rows[0]["variant"], "")
        self.assertIn(b"  ember-dark user     dark\n", self.run_cli("scheme").stdout)
        self.assertFalse(self.state.exists())
        (self.config / "schemes/ember-dark.json").write_text('{"variant":12}')
        self.assertEqual(
            self.run_cli("scheme", "list", code=1).stderr.decode(),
            f"error: {self.config}/schemes/ember-dark.json is not a scheme: "
            "invalid type: integer `12`, expected a string\n",
        )

    def test_split_wallpaper_and_legacy_wallpaper_location_match_saved_preset(self):
        picture = self.home / ".local/share/wallpapers/wall/contents/images/640x480.jpg"
        picture.parent.mkdir(parents=True)
        picture.touch()
        self.set_theme(
            json.dumps(
                {
                    "schema": 2,
                    "preset": "ember",
                    "name": "Ember",
                    "scheme": "ember-dark",
                    "variant": "dark",
                    "wallpaper": {
                        "path": str(self.data / "wallpapers/wall.jpg"),
                        "override": True,
                        "mode": "split",
                        "screens": {"DP-1": str(picture)},
                    },
                    "colors": {},
                    "shape": {
                        "radius": 4,
                        "gap": 2,
                        "border": 0,
                        "blur": True,
                        "opacity": 1.0,
                    },
                    "fonts": {"ui": "Inter", "mono": "Iosevka", "size": 13},
                }
            ).encode()
        )
        (self.config / "presets").mkdir(parents=True)
        (self.config / "presets/split.toml").write_text(
            f'preset = "ember"\nwallpaper = "{picture}"\n[screens]\nDP-1 = "{picture}"\n'
        )
        active = [
            row
            for row in json.loads(self.run_cli("preset", "list", "--json").stdout)
            if row["active"]
        ]
        self.assertEqual([row["preset"] for row in active], ["ember", "split"])
        self.assertEqual(active[-1]["screens"], {"DP-1": str(picture)})
        self.assertIn(b"* ember-dark shipped  dark\n", self.run_cli("scheme").stdout)

    def test_scheme_file_symlinks_stay_within_the_config_root(self):
        (self.config / "schemes").mkdir(parents=True)
        source = self.config / "look.json"
        source.write_text('{"variant":"light"}')
        link = self.config / "schemes/my-look.json"
        link.symlink_to("../look.json")
        self.assertIn(b"  my-look user     light\n", self.run_cli("scheme").stdout)
        link.unlink()
        link.symlink_to(self.root / "schemes/ember-dark.json")
        self.assertIn(
            b"a path led outside of the filesystem",
            self.run_cli("scheme", code=1).stderr,
        )

    def test_theme_commands_require_compatible_checkout(self):
        (self.root / "othala.toml").write_text('cli = "*"\nschema = 7\n')
        for cmd in ("theme", "preset", "scheme"):
            with self.subTest(command=cmd):
                self.assertEqual(
                    self.run_cli(cmd, code=1).stderr,
                    b"error: the config checkout is at schema 7, and othala 0.23.0 reads schema 8\n"
                    b"hint: run othala repo pull\n",
                )
        self.assertFalse(self.state.exists())
