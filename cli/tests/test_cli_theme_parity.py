"""The theme commands that change the look, run by Rust and by Python in twin sandboxes.

Each command runs once on each side from the same state. What must match: the
exit code, the messages, every file under HOME (the thumbnails by their
pixels: the two PNG encoders write different bytes), and the transaction each
one journals, which the other implementation must be able to roll back.
"""

import hashlib
import io
import json
import os
import re
import stat
import sys
import time
import unittest
from pathlib import Path

import cli_parity
import numpy as np
from PIL import Image
from test_render_parity import RUST, STUBS

from othala.resolve import now_utc

CLI = Path(__file__).resolve().parents[1]
STAMP = re.compile(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
TXN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
OK_LINE = re.compile(r"^ok: .*\n", re.MULTILINE)
EMBER = "wallhaven-ml96zk"


def picture(width: int, height: int, seed: int = 0) -> bytes:
    x = np.arange(width)[None, :, None] * 255 // width
    y = np.arange(height)[:, None, None] * 255 // height
    channels = [(x + seed) % 256, (y * 2 + seed) % 256, ((x + y) // 2 + seed * 3) % 256]
    pixels = np.concatenate(
        [np.broadcast_to(c, (height, width, 1)) for c in channels], axis=2
    )
    out = io.BytesIO()
    Image.fromarray(pixels.astype(np.uint8)).save(out, "PNG")
    return out.getvalue()


class Side:
    """One sandbox, driven by one implementation."""

    def __init__(self, test: unittest.TestCase, launcher: list[str]):
        self.case = cli_parity.CliParity()
        test.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.launcher = launcher
        self.sandbox = self.case.sandbox
        self.home = self.case.home
        self.state = self.home / ".local/state/othala"
        self.case.env["PYTHONPATH"] = str(CLI)
        self.bin = self.sandbox / "bin"
        self.case.env["PATH"] = str(self.bin)
        for name in (*STUBS, "pgrep"):
            stub = self.bin / name
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o755)
        package = self.home / f".local/share/wallpapers/{EMBER}/contents/images"
        package.mkdir(parents=True)
        (package / "640x360.png").write_bytes(picture(640, 360))
        (self.sandbox / "mine.png").write_bytes(picture(300, 200, seed=40))
        (self.sandbox / "other.png").write_bytes(picture(500, 300, seed=90))

    def cli(self, *args: str, code: int = 0, using: list[str] | None = None):
        self.case.launcher = using or self.launcher
        return self.case.cli(*args, code=code)

    def monitors(self, *names: str) -> None:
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
        doctor = self.bin / "kscreen-doctor"
        document = json.dumps({"outputs": outputs})
        doctor.write_text(f"#!/bin/sh\nprintf '%s\\n' '{document}'\n")
        doctor.chmod(0o755)

    def scrub(self, data: bytes) -> bytes:
        return STAMP.sub(b"<stamp>", data.replace(str(self.sandbox).encode(), b"<sb>"))

    def text(self, value: str) -> str:
        return TXN.sub("<txn>", value.replace(str(self.sandbox), "<sb>"))

    def messages(self, stderr: str) -> str:
        # Rust says `ok: <what>` for each operation it applies; Python's
        # transaction code does not yet, and says only the summary.
        return self.text(OK_LINE.sub("", stderr))

    def tree(self) -> dict[str, tuple[int, object]]:
        tree: dict[str, tuple[int, object]] = {}
        for path in sorted(self.home.rglob("*")):
            relative = path.relative_to(self.home)
            if path == self.state / "othala.lock" or path.is_relative_to(
                self.state / "txn"
            ):
                continue
            mode = path.lstat().st_mode
            if path.is_symlink():
                content: object = os.readlink(path)
            elif path.is_dir():
                content = None
            elif path.parent.name == "thumbs":
                image = Image.open(path)
                pixels = np.asarray(image)
                content = (
                    image.mode,
                    pixels.shape,
                    hashlib.sha256(pixels.tobytes()).hexdigest(),
                )
            else:
                content = self.scrub(path.read_bytes())
            tree[str(relative)] = (stat.S_IMODE(mode), content)
        return tree

    def transaction_ids(self) -> list[str]:
        return [
            row["id"] for row in json.loads(self.cli("txn", "list", "--json").stdout)
        ]

    def transactions(self) -> list[dict]:
        # In the order they ran. Rust salts ids at random, so two in one second
        # do not sort by when they ran.
        rows = json.loads(self.cli("txn", "list", "--json").stdout)[::-1]
        rows.sort(key=lambda row: row["started"])
        return [self.journal(row["id"]) for row in rows]

    def journal(self, txn_id: str) -> dict:
        shown = json.loads(self.cli("txn", "show", txn_id, "--json").stdout)
        return {
            "scope": shown["scope"],
            "status": shown["status"],
            "command": self.text(shown["command"]),
            "entries": [
                (
                    {k: v for k, v in e["op"].items() if k != "sha256"},
                    self.text(e["what"]),
                    e["status"],
                    e.get("note"),
                )
                for e in shown["entries"]
            ],
        }


@unittest.skipUnless(
    RUST.is_file() and os.geteuid() != 0, "needs the Rust binary and a non-root user"
)
class ThemeParityTests(unittest.TestCase):
    def setUp(self):
        self.rust = Side(self, [str(RUST)])
        self.python = Side(self, [sys.executable, "-m", "othala"])
        self.both_sides = (self.rust, self.python)

    def setup_both(self, *args: str) -> None:
        """Bring both sandboxes to the same state, with Rust."""
        for side in self.both_sides:
            side.cli(*args, using=[str(RUST)])

    def settle(self) -> None:
        """Let the clock pass the last apply on both sides.

        A changed state is stamped with the time and the generated files print
        the stamp, so whether they change depends on whether the second has
        moved on since that side last applied; and the sides last applied at
        different moments.
        """
        stamps = [
            json.loads((side.state / name).read_text())[key]
            for side in self.both_sides
            for name, key in (
                ("theme.json", "applied_at"),
                ("themes.json", "generated_at"),
            )
            if (side.state / name).exists()
        ]
        while stamps and now_utc() <= max(stamps):
            time.sleep(0.01)

    def same(
        self,
        *args: str,
        code: int = 0,
        repeat: bool = True,
        catalogue: bool = False,
        words: bool = True,
    ):
        """Run on both sides, and compare what each leaves behind.

        Again, the command changes nothing, unless it rebuilds the catalogue,
        whose `generated_at` moves with the clock.
        """
        self.settle()
        before = self.python.tree()
        self.assertEqual(before, self.rust.tree())
        rust, python = (side.cli(*args, code=code) for side in self.both_sides)
        self.assertEqual(rust.stdout, python.stdout)
        if words:
            self.assertEqual(
                self.rust.messages(rust.stderr),
                self.python.messages(python.stderr),
                args,
            )
        self.assertEqual(self.rust.tree(), self.python.tree(), args)
        self.assertEqual(self.rust.transactions(), self.python.transactions(), args)
        after = self.python.tree()
        if repeat and code == 0 and after != before:
            # The same command again changes nothing: not a file, not a journal.
            counted = [len(side.transaction_ids()) for side in self.both_sides]
            for side in self.both_sides:
                side.cli(*args)
                self.assertEqual(side.tree(), after, args)
            if not catalogue:
                self.assertEqual(
                    [len(side.transaction_ids()) for side in self.both_sides],
                    counted,
                    args,
                )
        return python

    def rolled_back_by_the_other(self, *args: str) -> None:
        """What Python journals, Rust undoes, and the other way round."""
        for apply, undo in (
            (self.python, [str(RUST)]),
            (self.rust, [sys.executable, "-m", "othala"]),
        ):
            # Rust salts ids at random, so a journal from the second of an
            # earlier one may sort before it and refuse to be "the latest".
            self.settle()
            before = apply.tree()
            known = apply.transaction_ids()
            apply.cli(*args)
            if apply.tree() == before:
                continue
            # Newest first, which is what `rollback` takes.
            for txn_id in sorted(
                set(apply.transaction_ids()) - set(known), reverse=True
            ):
                apply.cli("--yes", "txn", "rollback", txn_id, using=undo)
            self.assertEqual(apply.tree(), before, args)
            # Redo it, so the two sides stay level for the next step.
            apply.cli(*args)

    def test_set_unset_and_reapply_match_rust_and_repeat_quietly(self):
        self.setup_both("preset", "use", "ember")
        for args in (
            ("theme", "set", "shape.radius", "6", "colors.primary", "#ff0066"),
            ("theme", "set", "scheme", "ember-dark", "fonts.size", "13.5"),
            ("theme", "set", "shape.blur", "false", "name", "My Ember"),
            ("theme", "unset", "colors.primary", "no.such.key"),
            ("theme", "reapply"),
            ("theme", "unset", "--all"),
        ):
            with self.subTest(args=args):
                self.same(*args)
        self.same("--dry-run", "theme", "set", "shape.radius", "9")
        self.same("theme", "set", "layout.x", "1", code=1)
        self.same("theme", "set", "shape.radius", code=2, words=False)
        self.same("theme", "set", "a.b.c", "1", code=1)
        self.same("theme", "unset", "--all", "--dry-run")

    def test_set_and_unset_are_undone_by_the_other_implementation(self):
        self.setup_both("preset", "use", "ember")
        self.rolled_back_by_the_other("theme", "set", "shape.radius", "7")
        self.rolled_back_by_the_other("theme", "unset", "--all")

    def test_theme_wallpaper_own_and_carried_over_a_reapply(self):
        self.setup_both("preset", "use", "ember")
        self.same("theme", "wallpaper", "mine.png")
        self.same("theme", "reapply")
        self.same("theme", "set", "shape.gap", "9")
        self.same("theme", "wallpaper", "other.png")
        self.same("theme", "wallpaper", "no-such-file.png", code=1)
        self.same("theme", "wallpaper", "--own")
        self.same("theme", "reapply")
        self.rolled_back_by_the_other("theme", "wallpaper", "mine.png")

    def test_index_builds_the_catalogue_with_thumbnails_and_palettes(self):
        self.setup_both("preset", "use", "ember")
        for side in self.both_sides:
            (side.state / "themes.json").unlink()
        self.same("theme", "index", repeat=False)
        index = json.loads((self.python.state / "themes.json").read_text())
        (ember,) = [w for w in index["wallpapers"] if w["id"] == EMBER]
        self.assertTrue(Path(ember["thumb"]).is_file())
        self.assertTrue(ember["colors"])
        self.assertTrue(ember["color_names"])
        self.same("--dry-run", "theme", "index", repeat=False)
        self.rolled_back_by_the_other("theme", "index")

    def test_preset_save_use_and_rm(self):
        self.setup_both("preset", "use", "ember")
        self.same("theme", "set", "shape.radius", "5", "colors.accent", "#00ff66")
        self.same("theme", "wallpaper", "mine.png")
        self.same("preset", "save", "weekend", catalogue=True)
        self.same("preset", "save", "weekend", repeat=False)
        self.same("preset", "save", "ember", code=1)
        self.same("preset", "use", "nocturne")
        self.same("preset", "use", "weekend")
        self.same("preset", "list")
        self.same("preset", "rm", "ember", code=1)
        self.same("preset", "rm", "nothing", code=1)
        self.rolled_back_by_the_other("preset", "save", "second")
        self.same("preset", "rm", "weekend", repeat=False)
        self.same("preset", "rm", "weekend", code=1)

    def test_scheme_copy_set_and_rm(self):
        self.setup_both("preset", "use", "ember")
        self.same("scheme", "copy", "ember-dark", "mine", repeat=False)
        self.same("scheme", "copy", "ember-dark", "mine", code=1)
        self.same("scheme", "copy", "nothing", "other", code=1)
        self.same(
            "scheme",
            "set",
            "mine",
            "primary",
            "#ff0066",
            "accent",
            "#112233",
            catalogue=True,
        )
        self.same("scheme", "set", "ember-dark", "primary", "#ff0066", code=1)
        self.same("scheme", "set", "mine", "nonsense", "#ff0066", code=1)
        self.same("scheme", "set", "mine", "primary", "red", code=1)
        self.same("scheme", "set", "mine", "primary", code=2, words=False)
        self.same("theme", "set", "scheme", "mine")
        # The one in use is applied, and kept.
        self.same("scheme", "set", "mine", "primary", "#00aa88")
        self.same("scheme", "rm", "mine", code=1)
        self.same("theme", "unset", "scheme")
        self.same("scheme", "rm", "ember-dark", code=1)
        self.rolled_back_by_the_other("scheme", "copy", "daybreak-light", "second")
        self.same("scheme", "rm", "mine", repeat=False)
        self.same("scheme", "list")

    def test_split_wallpaper_lays_out_each_monitor(self):
        self.setup_both("preset", "use", "ember")
        for side in self.both_sides:
            side.monitors("DP-1", "DP-2")
        self.same("theme", "set", "wallpaper_mode", "split")
        self.same("theme", "wallpaper", "mine.png", "--screen", "DP-2")
        self.same("theme", "wallpaper", "other.png", "--screen", "DP-1")
        self.same("theme", "reapply")
        self.same("theme", "wallpaper", "mine.png")
        self.same("preset", "save", "split", catalogue=True)
        for side in self.both_sides:
            side.monitors("DP-2", "HDMI-A-1")
        self.same("theme", "reapply")
        self.same("preset", "use", "nocturne")
        self.same("preset", "use", "split")
        self.same("theme", "wallpaper", "--own")
        self.rolled_back_by_the_other(
            "theme", "wallpaper", "other.png", "--screen", "DP-2"
        )
        # Without a monitor to ask the picture shows on all of them, with a warning.
        for side in self.both_sides:
            (side.bin / "kscreen-doctor").unlink()
        self.same("theme", "reapply")

    def test_preset_use_applies_a_split_preset_that_ships_it(self):
        for side in self.both_sides:
            path = side.sandbox / "repo/presets/ember/preset.json"
            spec = json.loads(path.read_text())
            spec["wallpaper_mode"] = "split"
            path.write_text(json.dumps(spec))
            side.monitors("DP-1", "DP-2")
        self.same("preset", "use", "ember")
        self.same("theme", "set", "wallpaper_mode", "split")

    def test_check_reports_what_rust_does(self):
        self.same("theme", "check", repeat=False)
        for side in self.both_sides:
            repo = side.sandbox / "repo"
            (repo / "schemes/ember-dark.json").write_text('{"variant": "grey"}')
            manifest = repo / "assets/wallpapers.json"
            data = json.loads(manifest.read_text())
            data[EMBER]["themes"] = ["nocturne", "nothing"]
            data["broken"] = {"source_url": 1}
            manifest.write_text(json.dumps(data))
            fonts = repo / "assets/fonts.json"
            data = json.loads(fonts.read_text())
            data.pop(next(iter(data)))
            fonts.write_text(json.dumps(data))
        self.same("theme", "check", code=1, repeat=False)

    def test_dry_run_changes_nothing_and_says_the_same(self):
        self.setup_both("preset", "use", "ember")
        self.same("--dry-run", "theme", "set", "shape.radius", "9", repeat=False)
        self.same("--dry-run", "theme", "wallpaper", "mine.png", repeat=False)
        self.same("--dry-run", "preset", "save", "x", repeat=False)
        self.same("--dry-run", "scheme", "copy", "ember-dark", "x", repeat=False)

    def test_a_thumbnail_older_than_its_source_is_made_again(self):
        self.setup_both("preset", "use", "ember")
        for side in self.both_sides:
            package = side.home / f".local/share/wallpapers/{EMBER}/contents/images"
            (package / "640x360.png").write_bytes(picture(640, 360, seed=7))
            thumb = side.home / f".cache/othala/thumbs/{EMBER}.png"
            old = thumb.stat().st_mtime_ns
            os.utime(thumb, ns=(old - 10**10, old - 10**10))
        self.same("theme", "index", repeat=False)


if __name__ == "__main__":
    unittest.main()
