"""Compare the Python theme command bodies with the Rust CLI."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_render_parity import CONFIG, RUST, STUBS

from othala import modules
from othala._theme_files import ThemeError
from othala.cmd_theme import dry_run_preset_use, emit_stdout
from othala.paths import Paths
from othala.theme_apply import plan_preset_use


@unittest.skipUnless(RUST.is_file() and CONFIG.is_dir(), "needs the Rust binary")
class ThemeCommandParityTests(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = sandbox / "home"
        self.home.mkdir()
        stubs = sandbox / "bin"
        stubs.mkdir()
        for name in STUBS:
            stub = stubs / name
            # A dry run reaching a reload would leave a marker.
            stub.write_text("""#!/bin/sh
printf '%s\\n' "$0" >> "$HOME/reloaded"
""")
            stub.chmod(0o755)
        pgrep = stubs / "pgrep"
        pgrep.write_text("#!/bin/sh\nexit 1\n")
        pgrep.chmod(0o755)
        self.env = {
            "HOME": str(self.home),
            "PATH": str(stubs),
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "TMPDIR": str(sandbox / "tmp"),
            "TMUX_TMPDIR": str(sandbox / "tmp"),
            "OTHALA_ROOT": str(CONFIG),
            "LANG": "C",
            "NO_COLOR": "1",
        }
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.paths = Paths.from_env()
        self.local = Path(self.paths.local_toml)
        self.local.parent.mkdir(parents=True)
        self.names = modules.load_all(self.paths)
        listed = ", ".join(f'"{m.name}"' for m in self.names)
        self.local.write_text(f"[modules]\nenabled = [{listed}]\n")

    def rust(self, *args):
        return subprocess.run(
            [RUST, *args], env=self.env, capture_output=True, check=False
        )

    def snapshot(self):
        return {
            p.relative_to(self.home): (
                p.stat().st_mode,
                None if p.is_dir() else p.read_bytes(),
            )
            for p in self.home.rglob("*")
        }

    def test_emit_stdout_uses_active_state_and_matches_each_shipped_emitter(self):
        for preset in sorted((CONFIG / "presets").iterdir()):
            if not (preset / "preset.json").is_file():
                continue
            rust = self.rust("preset", "use", preset.name)
            self.assertEqual(rust.returncode, 0, rust.stderr.decode())
            before = self.snapshot()
            for app in sorted({app for m in self.names for app in m.emit}):
                with self.subTest(preset=preset.name, app=app):
                    rust = self.rust("emit", app, "--stdout")
                    self.assertEqual(rust.returncode, 0, rust.stderr.decode())
                    self.assertEqual(emit_stdout(self.paths, app), rust.stdout)
                    self.assertEqual(self.snapshot(), before)

    def test_emit_stdout_reports_an_inactive_theme(self):
        rust = self.rust("emit", "bat", "--stdout")
        self.assertEqual(rust.returncode, 1)
        with self.assertRaises(ThemeError) as caught:
            emit_stdout(self.paths, "bat")
        self.assertEqual(
            rust.stderr.decode(),
            f"error: {caught.exception}\nhint: {caught.exception.hint}\n",
        )

    def test_emit_stdout_accepts_older_active_state(self):
        rust = self.rust("preset", "use", "ember")
        self.assertEqual(rust.returncode, 0, rust.stderr.decode())
        state_file = Path(self.paths.state) / "theme.json"
        state = json.loads(state_file.read_bytes())
        del state["applied_at"], state["wallpaper"]["screens"]
        state_file.write_text(json.dumps(state))
        rust = self.rust("emit", "bat", "--stdout")
        self.assertEqual(rust.returncode, 0, rust.stderr.decode())
        self.assertEqual(emit_stdout(self.paths, "bat"), rust.stdout)

    def compare_dry_run(self, preset):
        before = self.snapshot()
        rust = self.rust("--dry-run", "preset", "use", preset)
        self.assertEqual(rust.returncode, 0, rust.stderr.decode())
        self.assertEqual(rust.stdout, b"")
        self.assertEqual(self.snapshot(), before)
        lines = []

        def log(mark, message):
            if mark not in ("skip", "debug"):
                lines.append(f"{mark}: {message}\n")

        self.assertEqual(dry_run_preset_use(self.paths, preset, log=log), 0)
        self.assertEqual("".join(lines).encode(), rust.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_shipped_preset_dry_run_matches_rust_before_and_after_apply(self):
        for preset in sorted((CONFIG / "presets").iterdir()):
            if not (preset / "preset.json").is_file():
                continue
            with self.subTest(preset=preset.name):
                self.compare_dry_run(preset.name)
                rust = self.rust("preset", "use", preset.name)
                self.assertEqual(rust.returncode, 0, rust.stderr.decode())
                self.compare_dry_run(preset.name)

    def test_dry_run_with_no_local_config_does_not_create_it(self):
        self.local.unlink()
        self.local.parent.rmdir()
        self.local.parent.parent.rmdir()
        self.compare_dry_run("ember")
        self.assertEqual(self.snapshot(), {})

    def test_saved_preset_plans_the_same_files_as_rust(self):
        self.local.write_text(
            '# mine\ntheme = "nocturne" # old\n\n'
            '[modules]\nenabled = ["bat"]\n\n'
            "[overrides.shape]\nradius = 17 # keep the comment\n"
        )
        saved = self.local.parent / "presets/weekend.toml"
        saved.parent.mkdir()
        saved.write_text(
            'preset = "ember"\nwallpaper = "/no/such/wallpaper.png"\n\n'
            '[screens]\nDP-1 = "/no/such/monitor-wallpaper.png"\n\n'
            "[overrides.shape]\nradius = 8\n"
        )
        self.compare_dry_run("weekend")
        plan = plan_preset_use(self.paths, "weekend")
        rust = self.rust("preset", "use", "weekend")
        self.assertEqual(rust.returncode, 0, rust.stderr.decode())
        rust_state = json.loads((Path(self.paths.state) / "theme.json").read_bytes())
        for write, done in plan.writes:
            with self.subTest(path=write.path):
                self.assertFalse(done)
                path = Path(write.path)
                self.assertEqual(path.stat().st_mode & 0o777, write.mode)
                contents = path.read_bytes()
                if write.loc.rel == "themes.json":
                    actual = json.loads(contents)
                    planned = json.loads(write.content)
                    del actual["generated_at"], planned["generated_at"]
                    self.assertEqual(actual, planned)
                else:
                    self.assertEqual(
                        write.content.replace(
                            plan.state["applied_at"].encode(),
                            rust_state["applied_at"].encode(),
                        ),
                        contents,
                    )
        self.compare_dry_run("weekend")
