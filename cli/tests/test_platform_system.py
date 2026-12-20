"""System files, units and their rollback, against the recorded output."""

import unittest
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala.context import Options
from othala.doctor import host as _doctor_host
from othala.machine import system as _machine_system
from othala.paths import Paths
from othala.txn import engine as txn
from othala.txn import fs as _txn_fs
from othala.ui.caps import PLAIN


@needs_twin
class SystemParity(unittest.TestCase):
    def test_install_verify_failure_takes_back_new_files_and_backups(self):
        entries = {"repo/system/etc/greetd/config.toml": "new\n"}
        twins = Twins(self, Machine(os_id="arch", files=entries))
        before = twins.recorded.tree(under="etc")
        recorded = twins.recorded.run("system", code=1)
        py = twins.python.run("system", code=1)
        self.assertEqual(recorded.stdout, py.stdout)
        self.assertEqual(recorded.calls, py.calls)
        self.assertIn("is not a root-owned 0644 file", py.stderr)
        self.assertIn("is not a root-owned 0644 file", recorded.stderr)
        self.assertEqual(twins.recorded.tree(under="etc"), before)
        self.assertEqual(twins.python.tree(under="etc"), before)
        journals = [twins.recorded.journals(), twins.python.journals()]
        self.assertEqual(journals[0], journals[1])
        self.assertEqual(journals[0][0]["status"], "rolled-back")

    def test_current_file_and_units_are_independent_and_revert(self):
        entries = {
            "home/.config/othala/local.toml": '[modules]\nenabled = ["starship", "foot", "snapper"]\n',
            "repo/system/etc/default/grub": "GRUB\n",
            "etc/default/grub": "GRUB\n",
        }
        units = ("greetd.service", "firewalld.service", "bluetooth.service")
        twins = Twins(self, Machine(os_id="arch", units=units, files=entries))
        for side in twins.sides:
            side.unit("greetd.service", "masked")
            side.unit("bluetooth.service", "static")
        recorded = twins.recorded.run("system")
        py = twins.python.run("system")
        self.assertEqual(recorded.stdout, py.stdout)
        self.assertEqual(recorded.stderr, py.stderr)
        self.assertEqual(recorded.calls, py.calls)
        self.assertEqual(twins.recorded.journals(), twins.python.journals())
        self.assertEqual(
            twins.recorded.tree(under="etc"), twins.python.tree(under="etc")
        )
        for side in twins.sides:
            (ident,) = side.txn_ids()
            side.run("--yes", "txn", "rollback", ident)
        self.assertEqual(twins.recorded.calls(), twins.python.calls())
        self.assertEqual(twins.recorded.journals(), twins.python.journals())
        self.assertEqual(
            (twins.python.stubs.state / "unit.firewalld.service").read_text(),
            "disabled\n",
        )


class SystemOps(unittest.TestCase):
    def test_wire_for_user_unit_and_revert_without_sudo(self):
        side = Side(self, [], Machine())
        side.unit("p.service", "disabled")
        with (
            patch.dict("os.environ", side.env, clear=True),
            patch.object(_txn_fs, "ETC", str(side.etc)),
        ):
            paths = Paths.from_env()
            result = txn.run(
                paths,
                "system",
                "othala system",
                [{"op": "enable_unit", "unit": "p.service", "user": True}],
            )
            assert result.id is not None
            record = txn.JournalStore(paths.state).load(result.id)["entries"][0]
            self.assertEqual(record["undo"], {"undo": "value", "prev": "disabled"})
            txn.rollback(paths, result.id)
        self.assertEqual(
            side.calls(),
            [
                "systemctl --user is-enabled p.service",
                "systemctl --user is-enabled p.service",
                "systemctl --user enable p.service",
                "systemctl --user is-enabled p.service",
                "systemctl --user is-enabled p.service",
                "systemctl --user disable p.service",
            ],
        )

    def test_system_and_doctor_units_match_and_include_pcscd(self):
        units = dict(_machine_system.UNITS)
        self.assertIn("pcscd.socket", units)
        self.assertEqual(units, _doctor_host._UNITS)

    def test_snapper_gating_in_plan_and_run(self):
        entries = {
            "repo/modules/system/snapper/module.json": (
                '{"label":"Snapshots","description":"d"}\n'
            ),
            "repo/system/etc/default/grub": "GRUB\n",
            **{
                f"repo/system/{rel}": f"{rel}\n"
                for rel in _machine_system.SNAPPER_FILES
            },
        }
        side = Side(self, [], Machine(os_id="arch", files=entries))
        with (
            patch.dict("os.environ", side.env, clear=True),
            patch.object(_txn_fs, "ETC", str(side.etc)),
        ):
            paths = Paths.from_env()
            fs = _txn_fs.TxnFs(paths)

            self.assertFalse(_machine_system.snapper_enabled(paths, etc=str(side.etc)))
            without = _machine_system.plan(fs, "20260101-000000", include_snapper=False)
            self.assertEqual([f.dest.rel for f in without], ["default/grub"])

            with_all = _machine_system.plan(fs, "20260101-000000", include_snapper=True)
            self.assertEqual(
                {f"etc/{f.dest.rel}" for f in with_all},
                {"etc/default/grub", *_machine_system.SNAPPER_FILES},
            )

            logged: list[tuple[str, str]] = []
            options = Options(
                dry_run=True,
                yes=True,
                no_input=True,
                caps=PLAIN,
                log=lambda level, message, **_kw: logged.append((level, message)),
            )
            _machine_system.run(paths, "othala system --dry-run", options)
            self.assertIn(("info", "1 system file(s) checked"), logged)
            disabled_calls = side.calls()
            for unit in _machine_system.SNAPPER_UNITS:
                self.assertNotIn(
                    f"systemctl list-unit-files --no-legend {unit}", disabled_calls
                )
            self.assertIn(
                "systemctl list-unit-files --no-legend greetd.service", disabled_calls
            )

            side.clear_calls()
            logged.clear()
            side.put(
                "home/.config/othala/local.toml",
                '[modules]\nenabled = ["starship", "snapper"]\n',
            )
            self.assertTrue(_machine_system.snapper_enabled(paths, etc=str(side.etc)))
            _machine_system.run(paths, "othala system --dry-run", options)
            self.assertIn(("info", "5 system file(s) checked"), logged)
            enabled_calls = side.calls()
            for unit in _machine_system.SNAPPER_UNITS:
                self.assertIn(
                    f"systemctl list-unit-files --no-legend {unit}", enabled_calls
                )

            side.clear_calls()
            logged.clear()
            side.put("home/.config/othala/local.toml", "")
            self.assertTrue(_machine_system.snapper_enabled(paths, etc=str(side.etc)))
            _machine_system.run(paths, "othala system --dry-run", options)
            self.assertIn(("info", "5 system file(s) checked"), logged)
            default_calls = side.calls()
            for unit in _machine_system.SNAPPER_UNITS:
                self.assertIn(
                    f"systemctl list-unit-files --no-legend {unit}", default_calls
                )

    def test_module_system_env_and_template_unit(self):
        entries = {
            "repo/modules/tools/netbird/module.json": (
                '{"label":"NetBird","description":"d",'
                '"system_service":"netbird@main.service",'
                '"system_env":{"file":"default/netbird","env":{"NB_ENABLE_PQ_MLKEM":"true"}},'
                '"options":{"ssh":{"label":"SSH","system_env":{"NB_ALLOW_SERVER_SSH":"true"}},'
                '"block-inbound":{"label":"Block","system_env":{"NB_BLOCK_INBOUND":"true"}}}}\n'
            ),
            "repo/system/etc/default/grub": "GRUB\n",
            "home/.config/othala/local.toml": (
                '[modules]\nenabled = ["netbird"]\n\n'
                '[modules.options]\nnetbird = ["ssh", "block-inbound"]\n'
            ),
        }
        side = Side(
            self,
            [],
            Machine(os_id="arch", units=("netbird@.service",), files=entries),
        )
        side.unit("netbird@main.service", "enabled")
        with (
            patch.dict("os.environ", side.env, clear=True),
            patch.object(_txn_fs, "ETC", str(side.etc)),
            patch.object(_doctor_host, "ROOT", side.root),
            patch.object(_machine_system, "_systemd_running", return_value=True),
            patch.object(_machine_system, "_unit_active", return_value=False),
        ):
            paths = Paths.from_env()
            logged: list[tuple[str, str]] = []
            options = Options(
                dry_run=True,
                yes=True,
                no_input=True,
                caps=PLAIN,
                log=lambda level, message, **_kw: logged.append((level, message)),
            )
            _machine_system.run(paths, "othala system --dry-run", options)
            self.assertIn(("info", "2 system file(s) checked"), logged)
            staged = (side.home / ".cache/othala/system/default/netbird").read_text()
            self.assertIn("NB_ENABLE_PQ_MLKEM=true\n", staged)
            self.assertIn("NB_ALLOW_SERVER_SSH=true\n", staged)
            self.assertIn("NB_BLOCK_INBOUND=true\n", staged)
            calls = side.calls()
            self.assertIn(
                "systemctl list-unit-files --no-legend netbird@main.service", calls
            )
            self.assertIn(
                "systemctl list-unit-files --no-legend netbird@.service", calls
            )

            # Doctor checks both the generated env file and the template unit.
            from othala.doctor.report import Section

            section = Section("system")
            _doctor_host.system(paths, section)
            messages = [(f["level"], f["message"]) for f in section.findings]
            self.assertIn(
                ("warn", "/etc/default/netbird is not installed; run othala system"),
                messages,
            )
            self.assertIn(("ok", "netbird@main.service is enabled"), messages)
            unresolved = (
                "warn",
                (
                    "/etc/resolv.conf is not a link to systemd-resolved's stub, so NetBird breaks "
                    "DNS when another VPN connects (docs/28-netbird.md)"
                ),
            )
            self.assertIn(unresolved, messages)

            (side.etc / "resolv.conf").symlink_to(
                "/run/systemd/resolve/stub-resolv.conf"
            )
            side.put("etc/default/netbird", staged)
            side.put("etc/default/grub", "GRUB\n")
            section = Section("system")
            _doctor_host.system(paths, section)
            messages = [(f["level"], f["message"]) for f in section.findings]
            self.assertIn(("ok", "2 system file(s) match the repository"), messages)
            self.assertNotIn(unresolved, messages)
            self.assertIn(
                ("ok", "/etc/resolv.conf links to systemd-resolved"), messages
            )
