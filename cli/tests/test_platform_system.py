"""System files, units and their rollback, against the recorded output."""

import unittest
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala.doctor import host as _doctor_host
from othala.machine import system as _machine_system
from othala.paths import Paths
from othala.txn import engine as txn
from othala.txn import fs as _txn_fs


@needs_twin
class SystemParity(unittest.TestCase):
    def test_install_verify_failure_takes_back_new_files_and_backups(self):
        for distro, existing in (("arch", False), ("fedora", True)):
            with self.subTest(distro=distro):
                entries = {"repo/system/etc/greetd/config.toml": "new\n"}
                if existing:
                    entries["etc/greetd/config.toml"] = "old\n"
                twins = Twins(self, Machine(os_id=distro, files=entries))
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
            "repo/system/etc/default/grub": "GRUB\n",
            "etc/default/grub": "GRUB\n",
        }
        units = ("greetd.service", "firewalld.service", "bluetooth.service")
        for distro in ("arch", "fedora"):
            with self.subTest(distro=distro):
                twins = Twins(self, Machine(os_id=distro, units=units, files=entries))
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
