"""The theme commands that change the look, against the output recorded from the Rust CLI.

Each command runs on the Python side from a fixed state. What must match what
was recorded (tests/golden/test_theme_apply.txt): the messages, every file under
HOME, and the transactions it journals. Catalogue thumbnail and colour fields
are left out of the comparison: the recording had them, this CLI has none.
"""

import json
import os
import re
import stat
import struct
import unittest
import zlib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import cli_contracts
import golden
from cli_contracts import STUBS, catalogue_fields

from othala import catalogue, cli, resolve

CLI = Path(__file__).resolve().parents[1]
STAMP = re.compile(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
TXN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
EMBER = "wallhaven-ml96zk"


def picture(width: int, height: int, color: str) -> bytes:
    """A solid PNG, since Rust decodes what it is given."""
    rgb = bytes.fromhex(color.removeprefix("#"))

    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body)
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    rows = (b"\0" + rgb * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def clock_main(sandbox: Path) -> Callable[[Sequence[str]], int]:
    """`cli.main` with a clock that moves a second on every run, so a command that
    would rewrite its output when the second changes is never held back by the
    test waiting for the real one."""
    ticks = sandbox / "clock"

    def main(argv: Sequence[str]) -> int:
        n = int(ticks.read_text()) + 1 if ticks.exists() else 1
        ticks.write_text(str(n))
        stamp = (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=n)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        with (
            patch.object(resolve, "now_utc", lambda: stamp),
            patch.object(catalogue, "now_utc", lambda: stamp),
        ):
            return cli.main(argv)

    return main


class Side:
    """One sandbox: a HOME and a checkout."""

    def __init__(self, test: unittest.TestCase):
        self.case = cli_contracts.CliContracts()
        test.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.sandbox = self.case.sandbox
        self.case.main = clock_main(self.sandbox)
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
        (package / "640x360.png").write_bytes(picture(640, 360, "#c81e1e"))
        (self.sandbox / "mine.png").write_bytes(picture(300, 200, "#1e50dc"))
        (self.sandbox / "other.png").write_bytes(picture(500, 300, "#28aa3c"))

    def cli(self, *args: str, code: int = 0):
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
        return self.text(stderr)

    def tree(
        self, *, compare_catalogues: bool = False
    ) -> dict[str, tuple[int, object]]:
        tree: dict[str, tuple[int, object]] = {}
        for path in sorted(self.home.rglob("*")):
            relative = path.relative_to(self.home)
            if (
                path == self.state / "othala.lock"
                or path.is_relative_to(self.state / "txn")
                or path.is_relative_to(self.home / ".cache")  # the thumbnails Rust kept
            ):
                continue
            mode = path.lstat().st_mode
            if path.is_symlink():
                content: object = os.readlink(path)
            elif path.is_dir():
                content = None
            elif compare_catalogues and path == self.state / "themes.json":
                content = catalogue_fields(self.scrub(path.read_bytes()))
            else:
                content = self.scrub(path.read_bytes())
            tree[str(relative)] = (stat.S_IMODE(mode), content)
        return tree

    def journals_on_disk(self) -> list[dict]:
        """In the order they ran: ids are salted at random, so two in one second
        do not sort by when they ran."""
        found = [
            json.loads(path.read_text())
            for path in sorted((self.state / "txn").glob("*/journal.json"))
        ]
        return sorted(found, key=lambda journal: journal["started"])

    def transaction_ids(self) -> list[str]:
        return [journal["id"] for journal in self.journals_on_disk()]

    def transactions(self) -> list[dict]:
        return [self.journal(journal) for journal in self.journals_on_disk()]

    def journal(self, shown: dict) -> dict:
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
                # The thumbnails the reference CLI cached, and this one does not.
                if e["op"].get("loc", {}).get("root") != "cache"
            ],
        }


class ThemeApplyTests(unittest.TestCase):
    def setUp(self):
        self.golden = golden.Log(self)
        self.python = Side(self)

    def setup_state(self, *args: str) -> None:
        self.python.cli(*args)

    def same(
        self,
        *args: str,
        code: int = 0,
        repeat: bool = True,
        catalogue: bool = False,
        words: bool = True,
    ):
        """Run the command, and compare what it leaves behind with the recording.

        Again, the command changes nothing, unless it rebuilds the catalogue,
        whose `generated_at` moves with the clock.
        """
        before = self.python.tree(compare_catalogues=True)
        stdout, stderr = self.golden.take("run")
        python = self.python.cli(*args, code=code)
        self.assertEqual(self.python.text(python.stdout), stdout)
        if words:
            self.assertEqual(self.python.messages(python.stderr), stderr, args)
        self.assertEqual(
            self.python.tree(compare_catalogues=True),
            self.golden.take("tree", tree=True),
            args,
        )
        self.assertEqual(
            self.python.transactions(), self.golden.take("transactions"), args
        )
        after = self.python.tree(compare_catalogues=True)
        if repeat and code == 0 and after != before:
            # The same command again changes nothing: not a file, not a journal.
            counted = len(self.python.transaction_ids())
            self.python.cli(*args)
            self.assertEqual(self.python.tree(compare_catalogues=True), after, args)
            if not catalogue:
                self.assertEqual(len(self.python.transaction_ids()), counted, args)
        return python

    def rolled_back(self, *args: str) -> None:
        """What a command journals, `txn rollback` undoes."""
        apply = self.python
        before = apply.tree()
        known = apply.transaction_ids()
        apply.cli(*args)
        if apply.tree() == before:
            return
        # Newest first, which is what `rollback` takes.
        for txn_id in sorted(set(apply.transaction_ids()) - set(known), reverse=True):
            apply.cli("--yes", "txn", "rollback", txn_id)
        self.assertEqual(apply.tree(), before, args)
        # Redo it, so the next step starts where this one did.
        apply.cli(*args)

    def test_set_unset_and_reapply_repeat_quietly(self):
        self.setup_state("preset", "use", "ember")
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

    def test_set_and_unset_are_undone(self):
        self.setup_state("preset", "use", "ember")
        self.rolled_back("theme", "set", "shape.radius", "7")
        self.rolled_back("theme", "unset", "--all")

    def test_theme_wallpaper_own_and_carried_over_a_reapply(self):
        self.setup_state("preset", "use", "ember")
        self.same("theme", "wallpaper", "mine.png")
        self.same("theme", "reapply")
        self.same("theme", "set", "shape.gap", "9")
        self.same("theme", "wallpaper", "other.png")
        self.same("theme", "wallpaper", "no-such-file.png", code=1)
        self.same("theme", "wallpaper", "--own")
        self.same("theme", "reapply")
        self.rolled_back("theme", "wallpaper", "mine.png")

    def test_index_drops_thumbnail_fields(self):
        self.setup_state("preset", "use", "ember")
        for side in (self.python,):
            (side.state / "themes.json").unlink()
        self.same("theme", "index", repeat=False)
        index = json.loads((self.python.state / "themes.json").read_text())
        (ember,) = [w for w in index["wallpapers"] if w["id"] == EMBER]
        self.assertNotIn("thumb", ember)
        self.assertNotIn("colors", ember)
        self.assertNotIn("color_names", ember)
        self.same("--dry-run", "theme", "index", repeat=False)
        self.rolled_back("theme", "index")

    def test_preset_save_use_and_rm(self):
        self.setup_state("preset", "use", "ember")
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
        self.rolled_back("preset", "save", "second")
        self.same("preset", "rm", "weekend", repeat=False)
        self.same("preset", "rm", "weekend", code=1)

    def test_scheme_copy_set_and_rm(self):
        self.setup_state("preset", "use", "ember")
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
        self.rolled_back("scheme", "copy", "daybreak-light", "second")
        self.same("scheme", "rm", "mine", repeat=False)
        self.same("scheme", "list")

    def test_split_wallpaper_lays_out_each_monitor(self):
        self.setup_state("preset", "use", "ember")
        self.python.monitors("DP-1", "DP-2")
        self.same("theme", "set", "wallpaper_mode", "split")
        self.same("theme", "wallpaper", "mine.png", "--screen", "DP-2")
        self.same("theme", "wallpaper", "other.png", "--screen", "DP-1")
        self.same("theme", "reapply")
        self.same("theme", "wallpaper", "mine.png")
        self.same("preset", "save", "split", catalogue=True)
        self.python.monitors("DP-2", "HDMI-A-1")
        self.same("theme", "reapply")
        self.same("preset", "use", "nocturne")
        self.same("preset", "use", "split")
        self.same("theme", "wallpaper", "--own")
        self.rolled_back("theme", "wallpaper", "other.png", "--screen", "DP-2")
        # Without a monitor to ask the picture shows on all of them, with a warning.
        for side in (self.python,):
            (side.bin / "kscreen-doctor").unlink()
        self.same("theme", "reapply")

    def test_preset_use_applies_a_split_preset_that_ships_it(self):
        self.setup_state("theme", "index")
        for side in (self.python,):
            path = side.sandbox / "repo/presets/ember/preset.json"
            spec = json.loads(path.read_text())
            spec["wallpaper_mode"] = "split"
            path.write_text(json.dumps(spec))
            side.monitors("DP-1", "DP-2")
        self.same("preset", "use", "ember")
        self.same("theme", "set", "wallpaper_mode", "split")

    def test_check_reports_the_recorded_problems(self):
        self.same("theme", "check", repeat=False)
        for side in (self.python,):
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

    def test_dry_run_changes_nothing(self):
        self.setup_state("preset", "use", "ember")
        self.same("--dry-run", "theme", "set", "shape.radius", "9", repeat=False)
        self.same("--dry-run", "theme", "wallpaper", "mine.png", repeat=False)
        self.same("--dry-run", "preset", "save", "x", repeat=False)
        self.same("--dry-run", "scheme", "copy", "ember-dark", "x", repeat=False)


if __name__ == "__main__":
    unittest.main()
