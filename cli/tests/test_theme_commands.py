"""The theme command bodies against the command line, on the real config payload."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from cli_contracts import STUBS

from othala import catalogue, modules
from othala._theme_files import ThemeError
from othala._txn_fs import Loc, TxnFs
from othala.cmd_theme import emit_stdout, preset_use
from othala.cmd_txn import Options, forward_logs
from othala.paths import Paths
from othala.theme_apply import plan_preset_use
from othala.txn import JournalStore, TxnError

CLI = Path(__file__).resolve().parents[1]
CONFIG = CLI.parent / "config"


@unittest.skipUnless(CONFIG.is_dir(), "needs the config payload")
class ThemeCommandTests(unittest.TestCase):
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

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "othala", *args],
            env={**self.env, "PYTHONPATH": str(CLI)},
            capture_output=True,
            check=False,
        )

    def snapshot(self):
        return {
            p.relative_to(self.home): (
                p.stat().st_mode,
                None if p.is_dir() else p.read_bytes(),
            )
            for p in self.home.rglob("*")
        }

    def test_emit_stdout_uses_active_state_for_each_shipped_emitter(self):
        for preset in sorted((CONFIG / "presets").iterdir()):
            if not (preset / "preset.json").is_file():
                continue
            done = self.cli("preset", "use", preset.name)
            self.assertEqual(done.returncode, 0, done.stderr.decode())
            before = self.snapshot()
            for app in sorted({app for m in self.names for app in m.emit}):
                with self.subTest(preset=preset.name, app=app):
                    done = self.cli("emit", app, "--stdout")
                    self.assertEqual(done.returncode, 0, done.stderr.decode())
                    self.assertEqual(emit_stdout(self.paths, app), done.stdout)
                    self.assertEqual(self.snapshot(), before)

    def test_emit_stdout_reports_an_inactive_theme(self):
        done = self.cli("emit", "bat", "--stdout")
        self.assertEqual(done.returncode, 1)
        with self.assertRaises(ThemeError) as caught:
            emit_stdout(self.paths, "bat")
        self.assertEqual(
            done.stderr.decode(),
            f"error: {caught.exception}\nhint: {caught.exception.hint}\n",
        )

    def test_emit_stdout_accepts_older_active_state(self):
        done = self.cli("preset", "use", "ember")
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        state_file = Path(self.paths.state) / "theme.json"
        state = json.loads(state_file.read_bytes())
        del state["applied_at"], state["wallpaper"]["screens"]
        state_file.write_text(json.dumps(state))
        done = self.cli("emit", "bat", "--stdout")
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(emit_stdout(self.paths, "bat"), done.stdout)

    def compare_dry_run(self, preset):
        before = self.snapshot()
        done = self.cli("--dry-run", "preset", "use", preset)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(done.stdout, b"")
        self.assertEqual(self.snapshot(), before)
        lines = []

        def log(mark, message, scope=None):
            if mark not in ("skip", "debug"):
                lines.append(f"{mark}: {message}\n")

        options = Options(
            dry_run=True, yes=False, no_input=True, color="never", log=log
        )
        with forward_logs(log):
            preset_use(self.paths, preset, f"othala preset use {preset}", options)
        self.assertEqual("".join(lines).encode(), done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_shipped_preset_dry_run_matches_the_command_before_and_after_apply(self):
        for preset in sorted((CONFIG / "presets").iterdir()):
            if not (preset / "preset.json").is_file():
                continue
            with self.subTest(preset=preset.name):
                index = Path(self.paths.state, "themes.json")
                if index.exists():
                    # Changing the preset rebuilds even a fresh index. Make
                    # its bytes differ from a new build whichever second runs.
                    mtime = index.stat().st_mtime_ns
                    data = index.read_bytes()
                    stamp = json.loads(data)["generated_at"]
                    index.write_bytes(
                        data.replace(stamp.encode(), b"1970-01-01T00:00:00Z", 1)
                    )
                    os.utime(index, ns=(mtime, mtime))
                self.compare_dry_run(preset.name)
                done = self.cli("preset", "use", preset.name)
                self.assertEqual(done.returncode, 0, done.stderr.decode())
                # A same-second apply can skip rewriting identical catalogue
                # bytes while still updating local.toml. Compare a fresh index.
                fresh = max(index.stat().st_mtime_ns, self.local.stat().st_mtime_ns)
                os.utime(index, ns=(fresh, fresh))
                self.assertFalse(catalogue.stale(self.paths))
                self.compare_dry_run(preset.name)

    def test_stale_catalogue_plan_across_a_clock_tick(self):
        applied = self.cli("preset", "use", "ember")
        self.assertEqual(applied.returncode, 0, applied.stderr.decode())
        index = Path(self.paths.state, "themes.json")
        saved_stamp = json.loads(index.read_bytes())["generated_at"]
        applied_bytes = catalogue.build(
            self.paths, {}, generated_at=saved_stamp
        ).content
        index.write_bytes(applied_bytes)
        next_second = (
            datetime.fromisoformat(saved_stamp) + timedelta(seconds=1)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        os.utime(index, ns=(0, 0))
        self.assertTrue(catalogue.stale(self.paths))

        def check(stamp, *, done):
            with patch("othala.catalogue.now_utc", return_value=stamp):
                plan = plan_preset_use(self.paths, "ember")
            ((write, already_done),) = [
                op for op in plan.writes if op[0].path == str(index)
            ]
            self.assertEqual(already_done, done)
            self.assertEqual(json.loads(write.content)["generated_at"], stamp)
            self.assertEqual(
                write.content.replace(stamp.encode(), saved_stamp.encode(), 1),
                applied_bytes,
            )

        check(saved_stamp, done=True)
        check(next_second, done=False)

        # A stale index whose generated_at differs from the planner's clock
        # is scheduled; compare every log line, including its write.
        index.write_bytes(
            applied_bytes.replace(saved_stamp.encode(), b"1970-01-01T00:00:00Z", 1)
        )
        os.utime(index, ns=(0, 0))
        with patch("othala.catalogue.now_utc", return_value=next_second):
            self.compare_dry_run("ember")

    def test_dry_run_with_no_local_config_does_not_create_it(self):
        self.local.unlink()
        self.local.parent.rmdir()
        self.local.parent.parent.rmdir()
        self.compare_dry_run("ember")
        self.assertEqual(self.snapshot(), {})

    def test_late_catalogue_write_failure_reverts_theme_before_hooks(self):
        Path(self.paths.state).mkdir(parents=True)
        before = self.local.read_bytes()
        write = TxnFs.write_file

        def fail_catalogue(fs, loc, content, mode, **kwargs):
            if loc == Loc("state", "themes.json"):
                raise OSError("fixture catalogue write failed")
            write(fs, loc, content, mode, **kwargs)

        options = Options(
            dry_run=False, yes=False, no_input=True, color="never", log=lambda *_: None
        )
        with (
            patch.object(TxnFs, "write_file", fail_catalogue),
            self.assertRaisesRegex(
                TxnError, "changes reverted.*catalogue write failed"
            ),
        ):
            preset_use(self.paths, "ember", "othala preset use ember", options)
        self.assertEqual(self.local.read_bytes(), before)
        self.assertFalse(Path(self.paths.generated).exists())
        self.assertFalse(Path(self.paths.state, "theme.json").exists())
        self.assertFalse((self.home / "reloaded").exists())
        (journal,) = JournalStore(self.paths.state).all()
        self.assertEqual(journal["status"], "rolled-back")
        self.assertTrue(
            any(
                e["op"].get("hook") == "bat-cache" and e["status"] == "pending"
                for e in journal["entries"]
            )
        )

    def test_saved_preset_plans_the_files_it_writes(self):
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
        done = self.cli("preset", "use", "weekend")
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        applied_state = json.loads((Path(self.paths.state) / "theme.json").read_bytes())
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
                            applied_state["applied_at"].encode(),
                        ),
                        contents,
                    )
        self.compare_dry_run("weekend")
