import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

from othala.commands import selfupdate as cmd_selfupdate
from othala.selfupdate import updater as selfupdate
from othala.selfupdate.updater import SelfUpdateError, Updater
from tests.test_selfupdate import Base


def done(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


class FakeTool:
    """Stands in for uv and the staged venv's Python."""

    def __init__(self, checkout: Path, *, sync_fails=False, version=None):
        self.checkout = checkout
        self.sync_fails = sync_fails
        self.version = version
        self.calls: list[list[str]] = []
        self.envs: list[str | None] = []

    def __call__(self, argv, *, env=None):
        self.calls.append(argv)
        new = self.checkout / "cli/.venv.new"
        if argv[0] == "uv":
            self.envs.append((env or {}).get("UV_PROJECT_ENVIRONMENT"))
            if self.sync_fails:
                return done(2, err="error: network unreachable")
            (new / "bin").mkdir(parents=True)
            (new / "lib").mkdir()
            (new / "marker").write_text("new")
            return done()
        if "sysconfig" in argv[-1]:
            return done(out=f"{new}/lib\n")
        return done(out=self.version or "othala 0.2.0\n")


class VenvTests(Base):
    def setUp(self):
        super().setUp()
        self.venv = self.checkout / "cli/.venv"
        self.venv.mkdir(parents=True)
        (self.venv / "marker").write_text("old")
        self.tool = FakeTool(self.checkout)
        self.updater = Updater(self.paths, git=self.git, tool=self.tool)
        which = mock.patch.object(shutil, "which", return_value="/usr/bin/uv")
        which.start()
        self.addCleanup(which.stop)

    def release(self, **files):
        self.commit("0.2.0", files=files)
        self.publish()

    def test_changed_lock_builds_the_venv_beside_and_swaps_it_in(self):
        self.release(**{"cli/uv.lock": "locked\n"})

        out = self.updater.update()

        self.assertEqual(out.kind, "updated")
        self.assertEqual((self.venv / "marker").read_text(), "new")
        self.assertEqual(
            sorted(
                p.name for p in (self.checkout / "cli").iterdir() if "venv" in p.name
            ),
            [".venv"],
        )
        self.assertEqual(self.tool.envs, [str(self.checkout / "cli/.venv.new")])
        self.assertIn("--locked", self.tool.calls[0])
        self.assertIn("--no-dev", self.tool.calls[0])
        pth = self.checkout / "cli/.venv.new/lib/othala.pth"
        self.assertFalse(pth.exists())  # moved with the venv
        self.assertEqual(
            (self.venv / "lib/othala.pth").read_text(), f"{self.checkout}/cli\n"
        )

    def test_unchanged_lock_leaves_the_venv_alone(self):
        self.release()

        self.updater.update()

        self.assertEqual((self.venv / "marker").read_text(), "old")
        self.assertEqual(self.tool.calls, [])

    def test_sync_failure_keeps_the_old_commit_and_venv(self):
        self.release(**{"cli/uv.lock": "locked\n"})
        before = self.head()
        self.updater = Updater(
            self.paths, git=self.git, tool=FakeTool(self.checkout, sync_fails=True)
        )

        with self.assertRaisesRegex(SelfUpdateError, "network unreachable"):
            self.updater.update()

        self.assertEqual(self.head(), before)
        self.assertEqual((self.venv / "marker").read_text(), "old")
        self.assertFalse((self.checkout / "cli/.venv.new").exists())

    def test_new_environment_that_reports_another_version_is_refused(self):
        self.release(**{"cli/uv.lock": "locked\n"})
        before = self.head()
        self.updater = Updater(
            self.paths,
            git=self.git,
            tool=FakeTool(self.checkout, version="othala 9.9.9\n"),
        )

        with self.assertRaisesRegex(SelfUpdateError, "9.9.9"):
            self.updater.update()

        self.assertEqual(self.head(), before)
        self.assertEqual((self.venv / "marker").read_text(), "old")
        self.assertFalse((self.checkout / "cli/.venv.new").exists())

    def test_failed_link_transaction_reverts_commit_and_discards_the_new_venv(self):
        self.release(**{"cli/uv.lock": "locked\n"})
        before = self.head()

        with (
            mock.patch.object(
                selfupdate.txn, "run", side_effect=selfupdate.txn.TxnError("boom")
            ),
            self.assertRaisesRegex(SelfUpdateError, "boom"),
        ):
            self.updater.update()

        self.assertEqual(self.head(), before)
        self.assertEqual((self.venv / "marker").read_text(), "old")
        self.assertFalse((self.checkout / "cli/.venv.new").exists())

    def test_missing_uv_refuses_before_moving(self):
        self.release(**{"cli/uv.lock": "locked\n"})
        before = self.head()

        with (
            mock.patch.object(shutil, "which", return_value=None),
            self.assertRaisesRegex(SelfUpdateError, "uv is not on PATH"),
        ):
            self.updater.update()

        self.assertEqual(self.head(), before)

    def test_dry_run_builds_nothing(self):
        self.release(**{"cli/uv.lock": "locked\n"})

        subprocess.run(["git", "-C", str(self.checkout), "fetch", "-q"], check=True)

        out = self.updater.update(dry_run=True)

        self.assertEqual(out.kind, "available")
        self.assertEqual(self.tool.calls, [])


class ReexecTests(Base):
    """After a venv swap the old process must not import anything more."""

    def setUp(self):
        super().setUp()
        self.venv = self.checkout / "cli/.venv"
        self.site = self.venv / "lib/site"
        self.site.mkdir(parents=True)
        (self.site / "lazydep.py").write_text('VALUE = "OLD"\n')
        (self.venv / "bin").mkdir()
        self.new = self.checkout / "cli/.venv.new"
        (self.new / "lib/site").mkdir(parents=True)
        (self.new / "lib/site/lazydep.py").write_text('VALUE = "NEW"\n')
        (self.new / "bin").mkdir()
        # Stands in for the new venv's `python -m othala self version`: a fresh
        # interpreter that imports a module lazily, from the swapped path.
        script = self.new / "bin/python"
        script.write_text(
            f'#!/bin/sh\nPYTHONPATH="{self.site}" exec "{sys.executable}" '
            '-c "import lazydep; print(lazydep.VALUE)"\n'
        )
        script.chmod(0o755)
        self.updater = Updater(self.paths, git=self.git)

    def test_the_process_after_the_swap_loads_the_new_packages(self):
        self.updater.swap_venv(self.new)
        code = (
            "import sys; sys.path.insert(0, sys.argv[2]); import lazydep; "
            "assert lazydep.VALUE == 'NEW'; "
            "from othala.selfupdate.updater import Updater; import othala.paths as p; "
            "Updater.reexec(type('U', (), {'venv': __import__('pathlib').Path(sys.argv[1])})())"
        )
        done = subprocess.run(
            [sys.executable, "-c", code, str(self.venv), str(self.site)],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "PYTHONPATH": str(Path(selfupdate.__file__).parent.parent),
            },
            check=False,
        )

        self.assertEqual(
            (done.returncode, done.stdout.strip()), (0, "NEW"), done.stderr
        )

    def test_the_command_replaces_the_process_after_it_has_said_what_it_did(self):
        self.commit("0.2.0", files={"cli/uv.lock": "locked\n"})
        self.publish()
        (self.venv / "marker").write_text("old")
        updater = Updater(self.paths, git=self.git, tool=FakeTool(self.checkout))
        options = mock.Mock(dry_run=False)
        order = []
        options.log = lambda *a, **k: order.append("log")
        with (
            mock.patch.object(shutil, "which", return_value="/usr/bin/uv"),
            mock.patch.object(cmd_selfupdate, "Updater", return_value=updater),
            mock.patch.object(cmd_selfupdate, "recover"),
            mock.patch.object(
                os, "execv", side_effect=lambda *a: order.append(("exec", a))
            ),
        ):
            cmd_selfupdate.update(self.paths, None, options)

        self.assertEqual(order[0], "log")
        python = str(self.venv / "bin/python")
        self.assertEqual(
            order[1],
            ("exec", (python, [python, "-s", "-B", "-m", "othala", "self", "version"])),
        )
        self.assertEqual((self.venv / "marker").read_text(), "new")
