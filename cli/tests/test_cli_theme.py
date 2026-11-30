"""Exercise the Python theme commands through their CLI entry point."""

import os
import sys
import unittest
from pathlib import Path

import cli_parity
from test_render_parity import RUST


@unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
class CliThemeTests(unittest.TestCase):
    def setUp(self):
        self.case = cli_parity.CliParity()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.case.launcher = [sys.executable, "-m", "othala"]
        self.case.env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])

    def test_preset_use_only_previews(self):
        before = self.case.sandbox_contents()
        self.case.cli("--dry-run", "preset", "use", "ember")
        preview = self.case.cli("preset", "use", "ember", "--dry-run")
        self.assertEqual(preview.stdout, "")
        self.assertIn(
            "plan: write ~/.local/state/othala/generated/foot.ini", preview.stderr
        )
        self.assertIn("info: would apply preset ember", preview.stderr)
        apply = self.case.cli("preset", "use", "ember", code=1)
        self.assertEqual(apply.stdout, "")
        self.assertIn("applying a preset is not yet ported", apply.stderr)
        self.assertEqual(self.case.sandbox_contents(), before)

    def test_emit_without_stdout_is_unavailable(self):
        before = self.case.sandbox_contents()
        emit = self.case.cli("emit", "foot", code=1)
        self.assertEqual(emit.stdout, "")
        self.assertIn("emit without --stdout is not yet ported", emit.stderr)
        self.assertEqual(self.case.sandbox_contents(), before)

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
