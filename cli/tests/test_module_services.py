"""`module add`, `rm` and the service verbs, with systemctl, pacman and friends stubbed on PATH."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RUST_BIN = os.environ.get("OTHALA_RUST_BIN")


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
            "PATH": f"{self.bin}{os.pathsep}{os.defpath}",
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
        result = subprocess.run(
            [sys.executable, "-m", "othala", *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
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

    def test_add_refuses_a_module_with_install_work_left_and_changes_nothing(self):
        self.module(
            "editor",
            install=[{"kind": "pkg", "arch": ["neovim", "git"]}],
        )
        self.stub("pacman", "echo git")
        result = self.cli("module", "add", "editor", code=1)
        self.assertIn("module editor still needs packages neovim", result.stderr)
        self.assertIn("this port does not run install recipes", result.stderr)
        self.assertEqual(self.enabled(), "[modules]\nenabled = []\n")
        self.assertFalse((self.state / "txn").exists())
        self.stub("pacman", "echo git; echo neovim")
        self.cli("module", "add", "editor")
        self.assertIn('enabled = ["editor"]', self.enabled())
        self.assertEqual(self.called(), ["pacman -Qq", "pacman -Qq"])

    def test_add_on_fedora_asks_rpm_and_needs_dnf(self):
        self.env["OTHALA_OS_ID"] = "fedora"
        self.module(
            "editor", install=[{"kind": "pkg", "arch": ["a"], "fedora": ["vim"]}]
        )
        result = self.cli("module", "add", "editor", code=1)
        self.assertIn(
            "dnf is missing; it is needed to install packages on Fedora", result.stderr
        )
        self.stub("dnf", "")
        self.stub("rpm", "")
        result = self.cli("module", "add", "editor", code=1)
        self.assertIn("module editor still needs packages vim", result.stderr)
        self.stub("rpm", "echo vim")
        self.cli("module", "add", "editor")
        self.assertEqual(self.called()[-1], "rpm -q --qf %{NAME}\\n vim")

    def test_add_refuses_release_recipes_and_unmet_npm_and_git_recipes(self):
        release = {
            "kind": "release",
            "version": {"github": "o/t"},
            "asset": "t-{version}",
            "platforms": {"x86_64": "x"},
            "dest": "~/.local/share/t/{version}",
            "links": {"~/.local/bin/t": "{dir}"},
        }
        self.module("rel", install=[release])
        result = self.cli("module", "add", "rel", code=1)
        self.assertIn("rel: a release download", result.stderr)
        self.module(
            "tools",
            install=[
                {"kind": "npm", "packages": ["pi"], "prefix": "~/.local/share/pi"},
                {"kind": "git", "url": "https://h/z.git", "dest": "~/.local/share/z"},
            ],
        )
        result = self.cli("module", "add", "tools", code=1)
        self.assertIn(
            "tools: npm packages pi; tools: the clone at ~/.local/share/z",
            result.stderr,
        )
        (self.home / ".local/share/pi/lib/node_modules/pi").mkdir(parents=True)
        (self.home / ".local/share/z/.git").mkdir(parents=True)
        self.stub("git", "echo https://h/z.git/")
        self.cli("module", "add", "tools")
        self.assertIn('enabled = ["tools"]', self.enabled())

    def test_concurrent_adds_do_not_overwrite_each_others_list(self):
        self.module("a", install=[{"kind": "pkg", "arch": ["pa"]}])
        self.module("b")
        # `a` takes a second inside its plan, while it holds the list it read.
        self.stub("pacman", "sleep 1; echo pa")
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
        # `a`'s unit takes a second to stop, after its plan read the list.
        self.stub("systemctl", "sleep 1")
        self.assertEqual(
            self.concurrent(["module", "rm", "a"], ["module", "rm", "b"]), [0, 0]
        )
        self.assertIn("enabled = []", self.enabled())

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
        time.sleep(0.4)
        two = start(second)
        codes = []
        for process in (one, two):
            _, stderr = process.communicate(timeout=30)
            codes.append(process.returncode)
            if process.returncode:
                self.fail(stderr)
        return codes


@unittest.skipUnless(RUST_BIN, "set OTHALA_RUST_BIN to the built Rust CLI")
class RustParity(Sandboxed):
    """Each implementation adds and removes modules like the other, and rolls back the other's journals."""

    def rust(self, *args):
        assert RUST_BIN is not None
        return subprocess.run(
            [RUST_BIN, *args],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )

    def tree(self):
        out = {}
        for path in sorted(self.home.rglob("*")):
            rel = path.relative_to(self.home)
            if rel.parts[:4] == (".local", "state", "othala", "txn") or path.is_dir():
                continue
            if path.name == "othala.lock":
                continue
            out[str(rel)] = (
                os.readlink(path) if path.is_symlink() else path.read_bytes()
            )
        return out

    def machine(self):
        # No requirement: one module is one transaction, and ids that tie within a second
        # (Rust's too) sort in no useful order.
        editor = self.module("editor", service="editor.socket")
        unit = editor / "home/.config/editorrc"
        unit.parent.mkdir(parents=True)
        unit.write_text("editor\n")
        merge = editor / "merge/.config/editor.conf"
        merge.parent.mkdir(parents=True)
        merge.write_text("[General]\nTheme=Dark\n")
        (self.home / ".config/editor.conf").write_text("[General]\nMine=1\n")

    def rollback_all(self, run):
        store = sorted(p.name for p in (self.state / "txn").iterdir())
        for txn_id in reversed(store):
            run("-y", "txn", "rollback", txn_id)

    def test_python_adds_and_rust_reads_and_rolls_back_the_journals(self):
        self.machine()
        before = self.tree()
        self.cli("module", "add", "editor")
        added = self.tree()
        self.assertIn(".config/editorrc", added)
        listed = self.rust("txn", "list").stdout
        self.assertIn("othala module add editor", listed)
        self.rollback_all(self.rust)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.local.read_text(), "[modules]\nenabled = []\n")

    def test_rust_adds_and_python_rolls_back(self):
        self.machine()
        before = self.tree()
        self.rust("module", "add", "editor")
        self.assertIn(".config/editorrc", self.tree())
        self.rollback_all(self.cli)
        self.assertEqual(self.tree(), before)

    def test_both_end_in_the_same_files_and_repeat_runs_change_nothing(self):
        self.machine()
        self.rust("module", "add", "editor")
        wanted = self.tree()
        self.rollback_all(self.rust)
        shutil.rmtree(self.state / "txn")
        self.cli("module", "add", "editor")
        self.assertEqual(self.tree(), wanted)
        count = len(list((self.state / "txn").iterdir()))
        self.cli("module", "add", "editor")
        self.rust("module", "add", "editor")
        self.assertEqual(len(list((self.state / "txn").iterdir())), count)
        self.cli("module", "rm", "editor")
        python = self.tree()
        self.rust("module", "add", "editor")
        self.rust("module", "rm", "editor")
        self.assertEqual(self.tree(), python)


if __name__ == "__main__":
    unittest.main()
