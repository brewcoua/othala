"""`diff` reports drift without writing."""

import json
import os
import unittest

import cli_contracts


@unittest.skipIf(os.geteuid() == 0, "the CLI refuses to run as root")
class CliDiffTests(unittest.TestCase):
    def setUp(self):
        self.case = cli_contracts.CliContracts()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def compare(self, *args: str):
        """`diff`, which must leave the sandbox as it was."""
        before = self.case.sandbox_contents()
        result = self.case.cli("diff", *args)
        self.assertEqual(self.case.sandbox_contents(), before)
        return result

    def test_no_drift_then_relink_and_stale(self):
        self.case.cli("link")
        empty = self.compare()
        self.assertEqual(empty.stdout, "")
        self.assertEqual(
            empty.stderr,
            "info: no drift: every link and merged key is in place\n",
        )
        self.assertEqual(self.compare("--json").stdout, "[]\n")

        link = self.case.home / ".config/starship.toml"
        link.unlink()
        link.symlink_to("../../repo/modules/tools/starship/home/.config/old.toml")
        link.with_name("stale.toml").symlink_to(
            "../../repo/modules/tools/starship/home/.config/stale.toml"
        )
        self.assertEqual(
            [row["change"] for row in json.loads(self.compare("--json").stdout)],
            ["relink", "stale"],
        )
        self.assertIn("~ link ~/.config/starship.toml → ", self.compare().stdout)

    def test_orders_merges_and_edits_after_pending_link(self):
        merge = self.case.checkout / "modules/tools/starship/merge/.config"
        merge.mkdir(parents=True)
        (merge / "app.json").write_text('{"ours":"é","remove":[1e-7,1e-5,-0.0]}\n')
        (merge / "apprc").write_text("[General]\nheld=old\nnew=ours\n")
        local = self.case.home / ".config/othala/local.toml"
        local.write_text(
            local.read_text() + '\n[merge.keep]\n".config/apprc" = ["[General] held"]\n'
        )
        self.case.cli("link")

        config = self.case.home / ".config"
        (config / "starship.toml").unlink()
        (config / "app.json").write_text('{"ours":"mine"}\n')
        (config / "apprc").write_text("[General]\nheld=mine\n")
        (merge / "apprc").write_text("[General]\nheld=old\nextra=new\nnew=ours\n")

        rows = json.loads(self.compare("--json").stdout)
        self.assertEqual(
            [(row["area"], row["change"]) for row in rows],
            [
                ("link", "create"),
                ("merge", "update"),
                ("merge", "edited"),
                ("merge", "edited"),
                ("merge", "edited"),
            ],
        )
        self.assertIsNone(rows[3]["yours"])
        self.assertEqual(rows[3]["ours"], "[1e-7,0.00001,-0.0]")
        self.assertIn("changed by hand: yours (removed)", self.compare().stdout)
