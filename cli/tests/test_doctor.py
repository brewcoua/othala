"""Doctor's text, colour, JSON and status under a sandbox HOME.

Some reports are compared with what the Rust CLI printed for the same state
(tests/golden/test_doctor.txt, sandbox path written `<sb>`). The userspace
Python readers have no openat2 fallback to warn about. The host fixture also
checks an unreadable or stale host without sudo.
"""

import contextlib
import io
import json
import os
import re
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import cli_contracts
import golden

from othala.doctor import host as _doctor_host
from othala.doctor import report as doctor
from othala.paths import Paths
from othala.txn.engine import JournalStore, new_journal
from othala.ui.caps import Caps


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.case = cli_contracts.CliContracts()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.golden = golden.Log(self)
        self.home = self.case.home
        self.repo = self.case.checkout
        self.commands = self.case.sandbox / "bin"
        self.launcher = self.home / ".local/bin/othala"
        self.launcher.parent.mkdir(parents=True)
        self.launcher.touch()
        self.case.env.update(
            PATH=str(self.commands), OTHALA_OS_ID="arch", OTHALA_HARDWARE=","
        )
        self.put("othala.toml", 'cli = ">=0.23.0"\nschema = 11\n')
        self.stub("git", 'printf " M modules/tools/starship/module.json\\n"')
        self.stub("findmnt", 'printf "ext4\\n"')
        self.stub("sudo", 'printf "unexpected sudo probe" > "$HOME/sudo-ran"; exit 1')

    def stub(self, name: str, body: str):
        executable = self.commands / name
        executable.write_text(f"#!/bin/sh\n{body}\n")
        executable.chmod(0o755)

    def put(self, relative: str, content: str, *, home: bool = False):
        path = (self.home if home else self.repo) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def hide(self, text: str) -> str:
        text = text.replace(str(self.case.sandbox), "<sb>")
        text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "<time>", text)
        return re.sub(r"\d{8}-\d{6}-[0-9a-f]{4}", "<txn>", text)

    def command(self, *, as_json: bool, color: str = "auto"):
        stdout, stderr = io.StringIO(), io.StringIO()
        before = self.case.sandbox_contents()
        with (
            patch.dict(os.environ, self.case.env, clear=True),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            status = doctor.command(
                Paths.from_env(),
                as_json=as_json,
                caps=Caps.detect(color),
                executable=self.launcher,
            )
        self.assertEqual(self.case.sandbox_contents(), before)
        return status, stdout.getvalue(), stderr.getvalue()

    def sections(self, code: int):
        status, stdout, stderr = self.command(as_json=True)
        self.assertEqual((status, stderr), (code, ""))
        report = json.loads(stdout)
        self.assertEqual(list(report), ["sections", "problems", "warnings"])
        return {section["name"]: section["findings"] for section in report["sections"]}

    def test_report_has_fixed_sections_and_warnings_do_not_fail(self):
        (self.repo / ".git").mkdir()
        sections = self.sections(0)
        self.assertEqual(
            list(sections),
            [
                "deps",
                "repo",
                "platform",
                "hardware",
                "links",
                "installer",
                "assets",
                "plasma",
                "system",
                "boot",
                "state",
            ],
        )
        self.assertEqual(sections["deps"], [{"level": "ok", "message": "git present"}])
        self.assertEqual(sections["system"], [])
        self.assertEqual(
            sections["installer"],
            [
                {
                    "level": "warn",
                    "message": (
                        "modules/ has uncommitted changes. If they are not yours, "
                        "something wrote through a link:"
                    ),
                    "details": [" M modules/tools/starship/module.json"],
                }
            ],
        )
        status, stdout, stderr = self.command(as_json=False)
        self.assertEqual((status, stdout), (0, ""))
        self.assertIn("\n       M modules/tools/starship/module.json\n", stderr)
        self.assertNotIn("\nsystem\n", stderr)
        self.assertTrue(stderr.endswith("info: no problems, 4 warning(s)\n"), stderr)

    @unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
    def test_cli_reports_an_incompatible_checkout_instead_of_refusing_it(self):
        self.put("othala.toml", 'cli = ">=0.99.0"\nschema = 99\n')
        self.case.env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
        before = self.case.sandbox_contents()
        result = self.case.cli("doctor", "--json", code=1)
        report = json.loads(result.stdout)
        self.assertEqual(report["sections"][0]["name"], "deps")
        self.assertGreaterEqual(report["problems"], 1)
        self.assertEqual(self.case.sandbox_contents(), before)

    def test_checkout_and_link_problems_fail_but_other_checks_still_run(self):
        self.put(".config/starship.toml", "mine", home=True)
        sections = self.sections(1)
        self.assertEqual(
            sections["links"],
            [
                {
                    "level": "problem",
                    "message": (
                        "starship: 1 path(s) occupied by something othala does not own; "
                        "run othala link"
                    ),
                }
            ],
        )
        self.assertEqual(sections["state"][0]["level"], "ok")
        status, stdout, stderr = self.command(as_json=False)
        self.assertEqual((status, stdout), (1, ""))
        self.assertTrue(stderr.endswith("error: 2 problem(s), 2 warning(s)\n"), stderr)

    def test_incompatible_checkout_and_legacy_links_are_reported_together(self):
        (self.repo / ".git").mkdir()
        self.put("othala.toml", 'cli = ">=0.99.0"\nschema = 99\n')
        legacy = self.launcher.with_name("oth")
        legacy.symlink_to(self.repo / "bin/oth")
        (self.home / ".zshenv").symlink_to(self.repo / "modules/tools/zsh/home/.zshenv")
        self.put(".zshrc", "vendor install", home=True)

        sections = self.sections(1)
        self.assertIn("run othala self update", sections["repo"][1]["message"])
        self.assertIn("left from the shell othala", sections["repo"][-1]["message"])
        self.assertIn("ZDOTDIR points at", sections["installer"][0]["message"])

    def test_report_matches_the_recording_for_clean_and_broken_checkouts(self):
        # The recording probed a launcher at this path; any executable will do.
        launcher = self.commands / "othala-reference"
        shutil.copy2(shutil.which("true") or "/usr/bin/true", launcher)
        self.launcher = launcher
        for code in (1, 0):
            if code == 0:
                (self.repo / ".git").mkdir()
            for as_json in (True, False):
                with self.subTest(code=code, as_json=as_json):
                    reference = self.golden.take("doctor")
                    status, out, err = self.command(as_json=as_json)
                    self.assertEqual(
                        (status, self.hide(out), self.hide(err)), tuple(reference)
                    )

    def test_checkout_status_failure_is_a_problem_and_keeps_other_sections(self):
        (self.repo / ".git").mkdir()
        self.stub("git", 'printf "fatal: bad index\\n" >&2; exit 128')
        self.stub("pacman", 'printf "othala-bin\\n"')
        sections = self.sections(1)
        self.assertIn(
            "belongs to the othala-bin package", sections["repo"][-1]["message"]
        )
        self.assertTrue(
            sections["installer"][0]["message"].endswith(
                "status --porcelain -- modules failed with status 128: fatal: bad index"
            ),
            sections["installer"],
        )

    def test_report_accepts_a_managed_config_payload_without_its_own_git_dir(self):
        checkout = self.home / ".local/share/othala/checkout"
        self.repo = checkout / "config"
        self.repo.parent.mkdir(parents=True)
        self.case.checkout.rename(self.repo)
        (checkout / ".git").mkdir()
        (checkout / ".git/HEAD").touch()
        (checkout / "agents").mkdir()
        (checkout / "cli/othala").mkdir(parents=True)
        (checkout / "cli/othala/__main__.py").touch()
        self.stub(
            "git",
            'if [ "$2" = core.hooksPath=/dev/null ] && [ "$8" = config/modules ] '
            '&& [ "$GIT_OPTIONAL_LOCKS" = 0 ]; then '
            'printf "?? config/modules/new.json\\n"; else exit 1; fi',
        )
        # The developer clone intentionally takes precedence over a managed
        # checkout for Paths.from_env; exercise the latter as resolved.
        self.case.env["OTHALA_ROOT"] = str(self.repo)
        resolved = Paths.from_env(self.case.env)
        with patch.object(
            Paths,
            "from_env",
            return_value=replace(resolved, managed_checkout=str(checkout)),
        ):
            sections = self.sections(0)
        self.assertTrue(sections["repo"][0]["message"].startswith("config checkout at"))
        self.assertEqual(
            sections["installer"][0]["details"], ["?? config/modules/new.json"]
        )

    def test_assets_links_and_transaction_findings_match_the_recording(self):
        (self.repo / ".git").mkdir()
        self.put(
            "modules/tools/theme/module.json", '{"label":"Theme","description":"d"}'
        )
        self.put("modules/tools/starship/merge/.config/doctor.json", '{"doctor":true}')
        self.put(
            ".config/othala/local.toml",
            '[modules]\nenabled = ["theme", "foot", "starship"]\n',
            home=True,
        )
        self.stub("fc-list", "exit 1")
        launcher = self.commands / "othala-reference"
        shutil.copy2(shutil.which("true") or "/usr/bin/true", launcher)
        self.launcher = launcher
        state = self.home / ".local/state/othala"
        store = JournalStore(state)
        store.save(new_journal("link", "othala link", []), new=True)
        package = ".local/share/wallpapers/wallhaven-ml96zk"
        self.put(f"{package}/actual-image.png", "wrong size", home=True)
        images = self.home / package / "contents/images"
        images.mkdir(parents=True)
        (images / "1x1.png").symlink_to("../../actual-image.png")
        sections = self.sections(1)
        self.assertIn(
            "a module's keys are not merged in", sections["links"][-1]["message"]
        )
        self.assertEqual(sections["assets"][0]["level"], "problem")
        self.assertEqual(sections["state"][-1]["level"], "problem")
        reference = self.golden.take("json")
        status, out, err = self.command(as_json=True)
        self.assertEqual((status, self.hide(out), self.hide(err)), tuple(reference))
        self.case.env.pop("NO_COLOR")
        reference = self.golden.take("colour")
        status, out, err = self.command(as_json=False, color="always")
        self.assertEqual((status, self.hide(out), self.hide(err)), tuple(reference))

    def test_system_and_boot_probes_with_no_real_host_files(self):
        (self.repo / ".git").mkdir()
        self.put(
            "modules/system/snapper/module.json",
            '{"label":"Snapshots","description":"d"}',
        )
        self.put(
            ".config/othala/local.toml",
            '[modules]\nenabled = ["starship", "foot", "snapper"]\n',
            home=True,
        )
        host = self.case.sandbox / "host"
        self.put("system/etc/othala-match", "same")
        self.put("system/etc/othala-missing", "new")
        self.put("system/etc/othala-differs", "new")
        (host / "etc").mkdir(parents=True)
        (host / "etc/othala-match").write_text("same")
        (host / "etc/othala-differs").write_text("old")
        (host / "boot/grub").mkdir(parents=True)
        (host / ".snapshots/1").mkdir(parents=True)
        cfg = host / "boot/grub/grub.cfg"
        cfg.touch()
        os.utime(cfg, (1, 1))
        (host / "boot/vmlinuz-test").touch()
        self.stub(
            "grub-mkconfig", 'printf "unexpected grub probe" > "$HOME/grub-ran"; exit 1'
        )
        self.stub(
            "findmnt",
            'case "$3" in /) printf "btrfs\\n";; /boot) printf "vfat\\n";; esac',
        )
        self.stub(
            "systemctl",
            """
case "$*" in
    "list-unit-files --no-legend greetd.service") printf "greetd.service enabled\\n";;
    "is-enabled greetd.service") printf "enabled\\n";;
esac
""",
        )
        with patch.object(_doctor_host, "ROOT", host):
            sections = self.sections(1)
        self.assertEqual(
            [f["level"] for f in sections["boot"]], ["ok", "ok", "problem"]
        )
        self.assertTrue(
            sections["boot"][-1]["message"].startswith("vmlinuz-test is newer")
        )
        self.assertTrue(
            sections["system"][0]["message"].startswith("/etc/othala-differs differs")
        )
        self.assertTrue(
            sections["system"][1]["message"].startswith(
                "/etc/othala-missing is not installed"
            )
        )
        self.assertEqual(sections["system"][2]["message"], "greetd.service is enabled")
        self.put("system/etc/unreadable", "mine")
        (host / "etc/unreadable").symlink_to("/does-not-exist")
        with patch.object(_doctor_host, "ROOT", host):
            self.assertIn(
                "cannot compare the system files without sudo",
                self.sections(1)["system"][0]["message"],
            )

    def test_pacman_findmnt_font_and_session_probes(self):
        (self.repo / ".git").mkdir()
        self.case.env["OTHALA_HARDWARE"] = "amd-cpu,amd-gpu"
        self.put(
            "modules/desktop/plasma/module.json", '{"label":"Plasma","description":"d"}'
        )
        self.put(
            "modules/tools/theme/module.json", '{"label":"Theme","description":"d"}'
        )
        self.put(
            ".config/othala/local.toml",
            '[modules]\nenabled = ["theme", "plasma"]\n',
            home=True,
        )
        self.stub("pacman", '[ "$1" = -T ]')
        self.stub("pgrep", '[ "$*" = "-x plasmashell" ] && printf "123\\n"')
        self.stub("fc-list", '[ "$*" != "-q Rubik" ]')
        sections = self.sections(0)
        self.assertEqual(sections["hardware"][0]["message"], "AMD CPU, AMD GPU")
        self.assertTrue(sections["hardware"][1]["message"].endswith("installed"))
        self.assertEqual(
            sections["assets"][-1]["message"],
            "font Rubik is missing; install ttf-rubik-vf",
        )
        self.assertEqual(
            sections["plasma"],
            [{"level": "ok", "message": "a Plasma session is running"}],
        )
        self.put(
            "modules/system/snapper/module.json",
            '{"label":"Snapshots","description":"d"}',
        )
        self.put(
            ".config/othala/local.toml",
            '[modules]\nenabled = ["theme", "plasma", "snapper"]\n',
            home=True,
        )
        self.stub("findmnt", "exit 1")
        self.assertIn(
            "skipping the snapshot checks", self.sections(0)["boot"][0]["message"]
        )

    def test_snapper_gating_for_system_and_boot(self):
        (self.repo / ".git").mkdir()
        self.put(
            "modules/system/snapper/module.json",
            '{"label":"Snapshots","description":"d"}\n',
        )
        self.put("system/etc/default/grub", "GRUB\n")
        for rel in _doctor_host.SNAPPER_FILES:
            self.put(f"system/{rel}", f"{rel}\n")

        host = self.case.sandbox / "host"
        (host / "etc/default").mkdir(parents=True)
        (host / "etc/default/grub").write_text("GRUB\n")
        (host / "boot/grub").mkdir(parents=True)
        (host / ".snapshots/1").mkdir(parents=True)
        kernel = host / "boot/vmlinuz-linux-lts"
        kernel.touch()
        os.utime(kernel, (1, 1))
        cfg = host / "boot/grub/grub.cfg"
        cfg.touch()
        os.utime(cfg, (2, 2))
        self.stub("grub-mkconfig", "exit 0")
        self.stub(
            "findmnt",
            'case "$3" in /) printf "btrfs\\n";; /boot) printf "vfat\\n";; esac',
        )
        self.stub(
            "systemctl",
            """
case "$*" in
    "list-unit-files --no-legend greetd.service") printf "greetd.service enabled\\n";;
    "is-enabled greetd.service") printf "enabled\\n";;
esac
""",
        )

        # snapper omitted from [modules] enabled: snapper files, units and snapshot checks skipped.
        with patch.object(_doctor_host, "ROOT", host):
            disabled = self.sections(0)
        system_messages = [f["message"] for f in disabled["system"]]
        self.assertEqual(system_messages[0], "1 system file(s) match the repository")
        for rel in _doctor_host.SNAPPER_FILES:
            self.assertFalse(
                any(rel in msg for msg in system_messages), system_messages
            )
        for unit in _doctor_host.SNAPPER_UNITS:
            self.assertFalse(
                any(unit in msg for msg in system_messages), system_messages
            )
        self.assertEqual(
            disabled["boot"],
            [
                {
                    "level": "ok",
                    "message": "the snapper module is not enabled; skipping snapshot checks",
                },
                {
                    "level": "ok",
                    "message": "/boot/grub/grub.cfg is newer than every kernel in /boot",
                },
            ],
        )

        # snapper explicitly enabled, and omitted [modules] enabled with snapper module present.
        for local_toml_content in (
            '[modules]\nenabled = ["starship", "snapper"]\n',
            "",
        ):
            with self.subTest(local_toml=local_toml_content):
                self.put(".config/othala/local.toml", local_toml_content, home=True)
                with patch.object(_doctor_host, "ROOT", host):
                    enabled = self.sections(0)
                messages = [f["message"] for f in enabled["system"]]
                for rel in _doctor_host.SNAPPER_FILES:
                    self.assertIn(
                        f"/{rel} is not installed; run othala system", messages
                    )
                for unit in _doctor_host.SNAPPER_UNITS:
                    self.assertTrue(
                        any(
                            msg.startswith(f"{unit} is not installed;")
                            for msg in messages
                        ),
                        messages,
                    )
                self.assertEqual(
                    enabled["boot"],
                    [
                        {"level": "ok", "message": "/ is btrfs"},
                        {"level": "ok", "message": "1 snapshot(s) in /.snapshots"},
                        {
                            "level": "ok",
                            "message": "/boot/grub/grub.cfg is newer than every kernel in /boot",
                        },
                    ],
                )


if __name__ == "__main__":
    unittest.main()
