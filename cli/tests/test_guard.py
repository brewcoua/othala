"""Arms the real-machine guard for the whole run (import side effect) and tests it."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _guard

from othala.paths import Paths


class Guard(unittest.TestCase):
    def test_paths_under_the_real_home_fail(self):
        real = next(iter(_guard.REAL_HOMES))
        with self.assertRaises(_guard.RealMachine):
            Paths.from_env({"HOME": real, "OTHALA_ROOT": "/x"})

    def test_paths_under_a_temp_home_pass(self):
        with tempfile.TemporaryDirectory() as home:
            paths = Paths.from_env({"HOME": home, "OTHALA_ROOT": "/x"})
            self.assertEqual(paths.home, home)

    def test_an_othala_process_must_not_inherit_the_real_home(self):
        real = next(iter(_guard.REAL_HOMES))
        with self.assertRaises(_guard.RealMachine):
            subprocess.run(
                [sys.executable, "-m", "othala", "root"],
                env={"HOME": real, "XDG_STATE_HOME": f"{real}/.local/state"},
                check=False,
            )

    def test_a_mutating_command_must_not_find_real_tools(self):
        with tempfile.TemporaryDirectory() as home:
            real = next(iter(_guard.REAL_HOMES))
            env = {"HOME": home, "PATH": os.defpath, "OTHALA_ROOT": real}
            dangerous = [t for t in _guard.DANGEROUS if _which(t)]
            if not dangerous:
                self.skipTest("no real tool on the default PATH")
            with self.assertRaises(_guard.RealMachine):
                subprocess.run(
                    [sys.executable, "-m", "othala", "module", "add", "x"],
                    env=env,
                    check=False,
                )
            stubs = Path(home) / "bin"
            stubs.mkdir()
            for tool in _guard.DANGEROUS:
                (stubs / tool).write_text("#!/bin/sh\n")
                (stubs / tool).chmod(0o755)
            _guard.check_env(
                ["othala", "module", "add"],
                {"HOME": home, "PATH": f"{stubs}{os.pathsep}/nonexistent"},
            )


def _which(tool: str) -> str | None:
    import shutil

    return shutil.which(tool, path=os.defpath)


if __name__ == "__main__":
    unittest.main()
