import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from othala import __version__


class SelfUpdateCommands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.checkout = self.home / ".local/share/othala/checkout"
        self.checkout.parent.mkdir(parents=True)
        self.upstream = self.root / "upstream"
        self.upstream.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": os.defpath,
            "PYTHONPATH": str(self.checkout / "cli"),
            "NO_COLOR": "1",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
        source = Path(__file__).resolve().parents[1] / "othala"
        shutil.copytree(
            source,
            self.upstream / "cli/othala",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        (self.upstream / "agents").mkdir()
        (self.upstream / "agents/README").touch()
        (self.upstream / "config").mkdir()
        (self.upstream / "config/othala.toml").write_text(
            'cli = ">=0.1.0"\nschema = 10\n'
        )
        self.git(self.upstream, "init", "-q", "-b", "master")
        self.git(self.upstream, "add", "-A")
        self.git(self.upstream, "commit", "-qm", "initial")
        self.git(self.root, "clone", "-q", str(self.upstream), str(self.checkout))
        self.before = self.git(self.checkout, "rev-parse", "HEAD")

        (self.upstream / "agents/README").write_text("updated\n")
        self.git(self.upstream, "commit", "-qam", "update")
        self.git(self.upstream, "tag", "v99.0.0")
        self.after = self.git(self.upstream, "rev-parse", "HEAD")

    def run_command(self, cwd, argv, code=0):
        result = subprocess.run(
            argv,
            cwd=cwd,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def git(self, cwd, *args):
        return self.run_command(cwd, ["git", *args]).stdout.strip()

    def cli(self, *args, code=0):
        return self.run_command(
            self.root, [sys.executable, "-m", "othala", *args], code
        )

    def test_check_and_dry_run_do_not_move_checkout(self):
        self.cli("self", "update", "--json", code=2)
        result = self.cli("self", "update", "--check", "--json")
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            {
                "current": __version__,
                "latest": "99.0.0",
                "tag": "v99.0.0",
                "newer": True,
            },
        )
        pin = self.cli("self", "update", "--check", "--to", f"v{__version__}")
        self.assertEqual(pin.stdout, f"othala {__version__} is the latest\n")
        del self.env["NO_COLOR"]
        newer = self.cli("--color=always", "self", "update", "--check")
        self.assertIn("othala \x1b[33m99.0.0\x1b[0m is available", newer.stdout)
        self.env["NO_COLOR"] = "1"
        self.assertEqual(self.git(self.checkout, "tag"), "")
        self.git(self.checkout, "fetch", "-q")
        dry = self.cli("self", "update", "--dry-run", "--to", "99.0.0")
        self.assertIn("would update the managed checkout", dry.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.before)
        self.assertFalse((self.home / ".local/state/othala").exists())

    def test_update_fast_forwards_and_refuses_an_explicit_root(self):
        self.env["OTHALA_ROOT"] = str(self.checkout / "config")
        rejected = self.cli("self", "update", code=1)
        self.assertIn("this install is not one", rejected.stderr)
        del self.env["OTHALA_ROOT"]
        result = self.cli("self", "update", "--to", "99.0.0")
        self.assertIn("updated the managed checkout", result.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.after)
        self.assertEqual((self.checkout / "agents/README").read_text(), "updated\n")


if __name__ == "__main__":
    unittest.main()
