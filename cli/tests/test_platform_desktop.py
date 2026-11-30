"""KScreen command argv and capture output compared with the Rust sandbox."""

import unittest
from unittest.mock import patch

from _twin import Machine, Side, Twins, needs_twin

from othala import display
from othala.cmd_txn import Options
from othala.paths import Paths

_DISPLAY = "display.primary(paths, args[-1], command, options)"
_CAPTURE = "print(kde.capture(paths), end='')"


@needs_twin
class DesktopParity(unittest.TestCase):
    def test_primary_checks_names_and_does_not_change_output_in_dry_run(self):
        twins = Twins(self, Machine(os_id="fedora"))
        for side in twins.sides:
            side.monitors("DP-2", "HDMI-A-1")
        for args, code in (
            (("--dry-run", "display", "primary", "HDMI-A-1"), 0),
            (("display", "primary", "DP-9"), 1),
            (("display", "primary", "HDMI-A-1"), 0),
        ):
            with self.subTest(args=args):
                rust = twins.rust.run(*args, code=code)
                py = twins.python.platform("display", _DISPLAY, *args, code=code)
                self.assertEqual(
                    (rust.stdout, rust.stderr, rust.calls),
                    (py.stdout, py.stderr, py.calls),
                )
        self.assertEqual(
            twins.python.calls(),
            ["kscreen-doctor -j"] * 3 + ["kscreen-doctor output.HDMI-A-1.priority.1"],
        )
        self.assertEqual(twins.python.journals(), [])

    def test_capture_reports_first_live_key_fragment_diffs_and_new_shortcuts(self):
        legacy = ".config/kglobalshortcutsrc"
        rc = ".config/kdeglobals"
        unknown = ".config/nocopyrc"
        fragment = "repo/modules/tools/starship/merge"
        twins = Twins(
            self,
            Machine(
                files={
                    f"{fragment}/{legacy}": "[kwin]\nA=Meta+A,Meta+A,Do A\n",
                    f"{fragment}/{rc}": "[General]\nColorScheme=Dark\n",
                    f"{fragment}/{unknown}": "[Group]\nValue=default\n",
                    f"{fragment}/ignored.json": "not a fragment",
                    f"home/{rc}": "[General][$i]\nColorScheme[$e]=Mine\nFont[fr]=B\n"
                    "Font=A\nFont=ignored\n\n[A][B]\nkey=value\n",
                    f"home/.local/state/othala/merged/{rc}": "[General]\nColorScheme=Dark\nFont=A\n",
                    f"home/{legacy}": "[kwin]\nA=Meta+Z,Meta+A,Do A\nB=Meta+B,Meta+B,Default\n"
                    "C=none,Meta+C\\,x,Do C\nD=none,none\n",
                }
            ),
        )
        before = twins.rust.tree()
        rust = twins.rust.run("kde", "capture")
        py = twins.python.platform("kde", _CAPTURE, "kde", "capture")
        self.assertEqual(
            py.stdout,
            (
                "# ~/.config/kdeglobals\n\n[General]\n# fragment: Dark\nColorScheme=Mine\n"
                "\n[A][B]\nkey=value\n"
                "# ~/.config/kglobalshortcutsrc\n\n[kwin]\n# fragment: Meta+A,Meta+A,Do A\n"
                "A=Meta+Z,Meta+A,Do A\nC=none,Meta+C\\,x,Do C\n"
                "# ~/.config/nocopyrc: no copy from a link yet; run `othala link` first\n"
            ),
        )
        self.assertEqual(
            (rust.stdout, rust.stderr, rust.calls), (py.stdout, py.stderr, py.calls)
        )
        self.assertEqual(twins.rust.tree(), before)
        self.assertEqual(twins.python.tree(), before)


class SplitDisplay(unittest.TestCase):
    def test_split_reapply_sees_primary_change_and_dry_run_leaves_it_alone(self):
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                side = Side(self, [], Machine())
                side.monitors("DP-2", "HDMI-A-1")
                options = Options(
                    dry_run, False, True, "never", lambda *args, **kw: None
                )
                with (
                    patch.dict("os.environ", side.env, clear=True),
                    patch.object(
                        display.resolve,
                        "read_state",
                        return_value={"wallpaper": {"mode": "split"}},
                    ),
                    patch.object(display.cmd_theme, "reapply") as reapply,
                ):
                    paths = Paths.from_env()
                    command = "othala display primary HDMI-A-1"
                    expect = ["kscreen-doctor -j"]
                    if not dry_run:
                        expect.append("kscreen-doctor output.HDMI-A-1.priority.1")
                    reapply.side_effect = lambda *_, side=side, expect=expect: (
                        self.assertEqual(side.calls(), expect)
                    )
                    self.assertEqual(
                        display.primary(paths, "HDMI-A-1", command, options), 0
                    )
                    reapply.assert_called_once_with(paths, command, options)
