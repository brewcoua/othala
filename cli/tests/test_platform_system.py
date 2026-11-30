"""Rust sandbox parity for system files, units and their rollback."""

import sys
import unittest
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala import _txn_fs, txn
from othala.paths import Paths

# Call the platform entry point while CLI dispatch is being ported separately.
_RUN = """
import sys
from functools import partial
from othala import cli, system, txn
from othala.cmd_txn import Options, forward_logs
from othala.paths import Paths

args = sys.argv[1:]
paths = Paths.from_env()
log = partial(cli._log, color="never")
options = Options("--dry-run" in args, True, True, "never", log)
command = " ".join(["othala", *args])
try:
    with forward_logs(log):
        sys.exit(system.run(paths, command, options))
except (OSError, txn.TxnError) as error:
    sys.exit(cli._fail(str(error), getattr(error, "hint", None), "never"))
"""


def python_run(side: Side, *args: str, code: int = 0):
    return side.run(*args, code=code, launcher=[sys.executable, "-c", _RUN])


@needs_twin
class SystemParity(unittest.TestCase):
    def test_install_verify_failure_takes_back_new_files_and_backups(self):
        for distro, existing in (("arch", False), ("fedora", True)):
            with self.subTest(distro=distro):
                entries = {"repo/system/etc/greetd/config.toml": "new\n"}
                if existing:
                    entries["etc/greetd/config.toml"] = "old\n"
                twins = Twins(self, Machine(os_id=distro, files=entries))
                before = twins.rust.tree(under="etc")
                rust = twins.rust.run("system", code=1)
                py = python_run(twins.python, "system", code=1)
                self.assertEqual(rust.stdout, py.stdout)
                self.assertEqual(rust.calls, py.calls)
                self.assertIn("is not a root-owned 0644 file", py.stderr)
                self.assertIn("is not a root-owned 0644 file", rust.stderr)
                self.assertEqual(twins.rust.tree(under="etc"), before)
                self.assertEqual(twins.python.tree(under="etc"), before)
                journals = twins.each("journals")
                self.assertEqual(journals[0], journals[1])
                self.assertEqual(journals[0][0]["status"], "rolled-back")

    def test_current_file_and_units_are_independent_and_revert(self):
        entries = {"repo/system/etc/default/grub": "GRUB\n", "etc/default/grub": "GRUB\n"}
        units = ("greetd.service", "firewalld.service", "bluetooth.service")
        for distro in ("arch", "fedora"):
            with self.subTest(distro=distro):
                twins = Twins(self, Machine(os_id=distro, units=units, files=entries))
                for side in twins.sides:
                    side.unit("greetd.service", "masked")
                    side.unit("bluetooth.service", "static")
                rust = twins.rust.run("system")
                py = python_run(twins.python, "system")
                self.assertEqual(rust.stdout, py.stdout)
                self.assertEqual(rust.stderr, py.stderr)
                self.assertEqual(rust.calls, py.calls)
                self.assertEqual(twins.rust.journals(), twins.python.journals())
                self.assertEqual(
                    twins.rust.tree(under="etc"), twins.python.tree(under="etc")
                )
                for side in twins.sides:
                    ident, = side.txn_ids()
                    side.run("--yes", "txn", "rollback", ident)
                self.assertEqual(twins.rust.calls(), twins.python.calls())
                self.assertEqual(twins.rust.journals(), twins.python.journals())
                self.assertEqual(
                    (twins.python.stubs.state / "unit.firewalld.service").read_text(),
                    "disabled\n",
                )


class SystemOps(unittest.TestCase):
    def test_rust_wire_for_user_unit_and_revert_without_sudo(self):
        side = Side(self, [], Machine())
        side.unit("p.service", "disabled")
        with patch.dict("os.environ", side.env, clear=True), patch.object(
            _txn_fs, "ETC", str(side.etc)
        ):
            paths = Paths.from_env()
            result = txn.run(
                paths, "system", "othala system",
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
