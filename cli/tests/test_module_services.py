"""`module add`, `rm` and the service verbs, with systemctl, pacman and friends stubbed on PATH."""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import inproc


class Sandboxed(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
        self.calls = self.root / "calls.log"
        self.local = self.home / ".config/othala/local.toml"
        self.state = self.home / ".local/state/othala"
        self.bin.mkdir()
        self.local.parent.mkdir(parents=True)
        self.local.write_text("[modules]\nenabled = []\n")
        self.env = {
            "HOME": str(self.home),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": "arch",
            "PATH": str(self.bin),
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "NO_COLOR": "1",
        }
        self.stub("systemctl", "")
        self.stub("pacman", "")

    def stub(self, name, body):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> {self.calls}\n{body}\n')
        path.chmod(0o755)

    def module(self, name, *, layer="tools", **fields):
        directory = self.repo / "modules" / layer / name
        directory.mkdir(parents=True)
        (directory / "module.json").write_text(
            json.dumps({"label": name.title(), "description": "example", **fields})
        )
        return directory

    def cli(self, *args, code=0):
        result = inproc.run(args, env=self.env, cwd=self.root)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def called(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def enabled(self):
        return self.local.read_text()


class ModuleServices(Sandboxed):
    def test_service_verbs_reload_before_they_start_or_enable(self):
        self.module("svc", service="svc.service")
        for verb, calls in {
            "start": ["daemon-reload", "start svc.service"],
            "stop": ["stop svc.service"],
            "enable": ["daemon-reload", "enable svc.service"],
            "disable": ["disable svc.service"],
        }.items():
            self.calls.unlink(missing_ok=True)
            self.cli("module", verb, "svc")
            self.assertEqual(self.called(), [f"systemctl --user {c}" for c in calls])

    def test_status_passes_systemctls_output_and_exit_code_through(self):
        self.module("svc", service="svc.service")
        self.stub("systemctl", 'echo "active ($*)"; exit 3')
        result = self.cli("module", "status", "svc", code=3)
        self.assertEqual(result.stdout, "active (--user status svc.service)\n")
        self.assertEqual(self.called(), ["systemctl --user status svc.service"])

    def test_a_module_without_a_service_is_an_error(self):
        self.module("plain")
        result = self.cli("module", "start", "plain", code=1)
        self.assertIn("error: module plain has no service", result.stderr)
        self.assertEqual(self.called(), [])
        self.cli("module", "start", "nope", code=1)

    def test_a_failing_systemctl_reports_its_own_complaint(self):
        self.module("svc", service="svc.service")
        self.stub("systemctl", 'echo "unit not found" >&2; exit 5')
        result = self.cli("module", "stop", "svc", code=1)
        self.assertIn(
            "error: systemctl --user stop svc.service failed with status 5: unit not found",
            result.stderr,
        )

    def test_dry_run_says_what_would_run(self):
        self.module("svc", service="svc.service")
        result = self.cli("module", "start", "svc", "--dry-run")
        self.assertIn("info: would run systemctl --user daemon-reload", result.stderr)
        self.assertIn(
            "info: would run systemctl --user start svc.service", result.stderr
        )
        self.assertEqual(self.called(), [])

    def test_add_links_then_enables_and_starts_the_service_and_rm_stops_it_first(self):
        directory = self.module("svc", service="svc.socket")
        unit = directory / "home/.config/systemd/user/svc.socket"
        unit.parent.mkdir(parents=True)
        unit.write_text("[Socket]\n")
        link = self.home / ".config/systemd/user/svc.socket"
        self.stub("systemctl", f'[ -L "{link}" ] && echo linked >> {self.calls}')
        self.cli("module", "add", "svc")
        self.assertTrue(link.is_symlink())
        self.assertEqual(
            self.called(),
            [
                "pacman -Qq",
                "systemctl --user daemon-reload",
                "linked",
                "systemctl --user enable --now svc.socket",
                "linked",
            ],
        )
        self.calls.unlink()
        self.cli("module", "rm", "svc")
        self.assertEqual(
            self.called(), ["systemctl --user disable --now svc.socket", "linked"]
        )
        self.assertFalse(link.is_symlink())
        self.assertIn("enabled = []", self.enabled())

    def test_a_service_that_will_not_start_is_a_warning_not_a_rollback(self):
        self.module("svc", service="svc.socket")
        self.stub("systemctl", "echo boom >&2; exit 1")
        result = self.cli("module", "add", "svc")
        self.assertIn(
            "warn: svc.socket did not start: systemctl --user daemon-reload failed with "
            "status 1: boom; othala module start svc retries",
            result.stderr,
        )
        self.assertIn('enabled = ["svc"]', self.enabled())
        result = self.cli("module", "rm", "svc")
        self.assertIn(
            "warn: svc.socket was not stopped: systemctl --user disable --now svc.socket failed",
            result.stderr,
        )
        self.assertIn("enabled = []", self.enabled())

    def test_removal_stops_and_unlinks_dependents_before_their_prerequisite(self):
        unit_dir = self.home / ".config/systemd/user"
        for name, requires in (("base", []), ("editor", ["base"])):
            directory = self.module(name, requires=requires, service=f"{name}.service")
            source = directory / f"home/.config/systemd/user/{name}.service"
            source.parent.mkdir(parents=True)
            source.touch()
        self.cli("module", "add", "editor")
        self.calls.unlink()
        self.stub(
            "systemctl",
            f'test -L "{unit_dir}/$4" || exit 1\n'
            f'if [ "$4" = base.service ]; then test ! -L "{unit_dir}/editor.service" || exit 1; fi\n'
            f'echo "linked $4" >> "{self.calls}"',
        )

        self.cli("module", "rm", "base")
        self.assertEqual(
            self.called(),
            [
                "systemctl --user disable --now editor.service",
                "linked editor.service",
                "systemctl --user disable --now base.service",
                "linked base.service",
            ],
        )
        self.assertFalse((unit_dir / "base.service").is_symlink())
        self.assertFalse((unit_dir / "editor.service").is_symlink())
        self.assertIn("enabled = []", self.enabled())

    def test_add_applies_merges_and_fallbacks_in_the_one_transaction(self):
        directory = self.module("app", emit=["app"])
        merge = directory / "merge/.config/apprc"
        merge.parent.mkdir(parents=True)
        merge.write_text("[General]\nTheme=Dark\n")
        emitter = directory / "emit/app"
        emitter.mkdir(parents=True)
        (emitter / "emit.toml").write_text(
            '[[output]]\npath = "{{ paths.generated }}/app"\ntemplate = "t"\nfallback = "plain"\n'
        )
        (emitter / "t").write_text("t\n")
        (emitter / "plain").write_text("plain\n")
        result = self.cli("module", "add", "app")
        self.assertIn(
            "no preset is active, so app gets its fallback files", result.stderr
        )
        self.assertEqual((self.home / ".config/apprc").read_text(), merge.read_text())
        self.assertEqual((self.state / "generated/app").read_text(), "plain\n")
        self.assertIn('enabled = ["app"]', self.enabled())
        journals = [p for p in (self.state / "txn").iterdir()]
        self.assertEqual(len(journals), 1)

    def test_concurrent_adds_do_not_overwrite_each_others_list(self):
        self.module("a", install=[{"kind": "pkg", "arch": ["pa"]}])
        self.module("b")
        # `a` stays inside its plan, holding the list it read, until `b` has started.
        self.stub("pacman", f"{self.hold()}; echo pa")
        self.assertEqual(
            self.concurrent(["module", "add", "a"], ["module", "add", "b"]), [0, 0]
        )
        self.assertEqual(
            json.loads(self.enabled().split("=", 1)[1].replace("\n", "")), ["a", "b"]
        )

    def test_concurrent_removals_do_not_overwrite_each_others_list(self):
        self.module("a", service="a.service")
        self.module("b")
        self.local.write_text('[modules]\nenabled = ["a", "b"]\n')
        # `a`'s unit stops once `b` has started, after its plan read the list.
        self.stub("systemctl", self.hold())
        self.assertEqual(
            self.concurrent(["module", "rm", "a"], ["module", "rm", "b"]), [0, 0]
        )
        self.assertIn("enabled = []", self.enabled())

    def hold(self) -> str:
        """A stub's body: say it is running, wait for the second command to start, then a little longer."""
        ready, go = self.root / "ready", self.root / "go"
        # The stubs' PATH holds only the stubs: `sleep` is the one real program they need.
        sleep = self.bin / "sleep"
        if not sleep.exists():
            sleep.symlink_to(shutil.which("sleep") or "/usr/bin/sleep")
        return f": > {ready}; while [ ! -e {go} ]; do sleep 0.01; done; sleep 0.3"

    def concurrent(self, first, second):
        def start(args):
            return subprocess.Popen(
                [sys.executable, "-m", "othala", *args],
                cwd=self.root,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )

        one = start(first)
        ready = self.root / "ready"
        deadline = time.monotonic() + 15
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.005)
        two = start(second)
        (self.root / "go").touch()
        codes = []
        for process in (one, two):
            _, stderr = process.communicate(timeout=30)
            codes.append(process.returncode)
            if process.returncode:
                self.fail(stderr)
        return codes


if __name__ == "__main__":
    unittest.main()
