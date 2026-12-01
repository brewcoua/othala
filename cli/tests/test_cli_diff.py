"""`diff` reports drift without writing."""

import json
import os
import unittest
from unittest.mock import patch

import cli_contracts

from othala import catalogue, resolve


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
            "info: no drift: every link is in place and the theme is current\n",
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

    def test_orders_merges_edits_and_theme_drift_after_pending_link(self):
        merge = self.case.checkout / "modules/tools/starship/merge/.config"
        merge.mkdir(parents=True)
        (merge / "app.json").write_text('{"ours":"é","remove":[1e-7,1e-5,-0.0]}\n')
        (merge / "apprc").write_text("[General]\nheld=old\nnew=ours\n")
        local = self.case.home / ".config/othala/local.toml"
        local.write_text(
            local.read_text() + '\n[merge.keep]\n".config/apprc" = ["[General] held"]\n'
        )
        self.case.cli("link")
        self.case.cli("preset", "use", "ember")

        config = self.case.home / ".config"
        (config / "starship.toml").unlink()
        (config / "app.json").write_text('{"ours":"mine"}\n')
        (config / "apprc").write_text("[General]\nheld=mine\n")
        (merge / "apprc").write_text("[General]\nheld=old\nextra=new\nnew=ours\n")
        generated = self.case.home / ".local/state/othala/generated/foot.ini"
        generated.unlink()
        theme_state = generated.parents[1] / "theme.json"
        theme_state.chmod(0o600)

        rows = json.loads(self.compare("--json").stdout)
        self.assertEqual(
            [(row["area"], row["change"]) for row in rows],
            [
                ("link", "create"),
                ("merge", "update"),
                ("merge", "edited"),
                ("merge", "edited"),
                ("merge", "edited"),
                ("theme", "update"),
                ("theme", "create"),
            ],
        )
        self.assertIsNone(rows[3]["yours"])
        self.assertEqual(rows[3]["ours"], "[1e-7,0.00001,-0.0]")
        self.assertIn("changed by hand: yours (removed)", self.compare().stdout)
        generated.mkdir()
        self.assertEqual(
            json.loads(self.compare("--json").stdout)[-1]["change"], "update"
        )

    def test_split_wallpaper_tracks_an_added_monitor(self):
        # The clock is the test's: it stands still until the test moves it on.
        now = ["2026-01-01T00:00:00Z"]
        self.enterContext(patch.object(resolve, "now_utc", lambda: now[0]))
        self.enterContext(patch.object(catalogue, "now_utc", lambda: now[0]))
        self.case.cli("link")
        self.case.cli("preset", "use", "ember")
        doctor = self.case.sandbox / "bin/kscreen-doctor"

        def monitors(*names: str) -> None:
            outputs = [
                {
                    "name": name,
                    "connected": True,
                    "enabled": True,
                    "priority": i + 1,
                    "pos": {"x": 1920 * i, "y": 0},
                    "scale": 1,
                    "rotation": 1,
                    "currentModeId": "",
                    "size": {"width": 1920, "height": 1080},
                    "modes": [],
                }
                for i, name in enumerate(names)
            ]
            doctor.write_text(
                "#!/bin/sh\ncat <<'EOF'\n"
                + json.dumps({"outputs": outputs})
                + "\nEOF\n"
            )
            doctor.chmod(0o755)

        monitors("DP-1")
        local = self.case.home / ".config/othala/local.toml"
        local.write_text(
            local.read_text() + '\n[overrides]\nwallpaper_mode = "split"\n'
        )
        wallpaper = self.case.home / "picture.png"
        wallpaper.write_bytes(b"wallpaper")
        self.case.cli("theme", "wallpaper", str(wallpaper))
        self.assertEqual(self.compare("--json").stdout, "[]\n")

        # A changed state is stamped with the time, and the generated files
        # print that stamp ("# written: ..."): they drift once the clock has
        # moved on from the last apply and not before.
        state = self.case.home / ".local/state/othala"
        now[0] = "2026-01-01T00:00:01Z"

        monitors("DP-1", "DP-2")
        self.assertEqual(
            json.loads(self.compare("--json").stdout),
            [
                {"area": "theme", "change": "update", "path": str(state / name)}
                for name in (
                    "theme.json",
                    "generated/foot.ini",
                    "generated/starship.toml",
                )
            ],
        )
