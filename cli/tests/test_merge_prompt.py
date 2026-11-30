"""`link` asking about a hand-edited key, in a pseudo-terminal: Rust's menu and Python's draw the same bytes.

Both binaries run on identical machines with the keys sent one at a time, as a
person types them, and the whole terminal output is compared (colour off, which
is what `NO_COLOR` asks of `inquire`).
"""

import fcntl
import json
import os
import pty
import re
import select
import struct
import subprocess
import termios
import time

from twin import Side, Twin

APP = "[General]\nheld=old\n"
QUESTION = "? ~/.config/apprc [General] held was changed by hand"
KEPT = (
    '[modules]\nenabled = ["m"]\n\n[merge.keep]\n".config/apprc" = ["[General] held"]\n'
)
UP, DOWN, ENTER, ESC, CTRL_C = b"\x1b[A", b"\x1b[B", b"\r", b"\x1b", b"\x03"


def in_terminal(
    side: Side, keys: list[bytes], args: tuple[str, ...] = ("link",)
) -> tuple[int, bytes]:
    """`link` (or `args`) with a terminal for stdin and stderr; the keys sent after each pause."""
    env = {k: v for k, v in side.env.items() if k != "CI"}
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
    process = subprocess.Popen(
        [*side.launcher, *args],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        cwd=side.base,
        close_fds=True,
    )
    os.close(slave)
    out = b""

    def pump(seconds: float) -> None:
        nonlocal out
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                out += chunk

    try:
        pump(0.8)
        for key in keys:
            os.write(master, key)
            pump(0.3)
        pump(0.5)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise AssertionError(f"still waiting for a key: {out!r}") from None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
    return process.returncode, out


class MergePrompt(Twin):
    def setUp(self):
        super().setUp()
        for side in self.sides:
            side.make_checkout(
                {
                    "modules/tools/m/module.json": json.dumps(
                        {"label": "M", "description": "d"}
                    ),
                    "modules/tools/m/merge/.config/apprc": APP,
                }
            )
            side.write(".config/othala/local.toml", '[modules]\nenabled = ["m"]\n')
            side.run("link")
            side.write(".config/apprc", "[General]\nheld=mine\n")

    def ask(self, *keys: bytes) -> tuple[bytes, str, str]:
        """What both print for these keys, which must agree; and the files left."""
        (rust_code, rust_out), (python_code, python_out) = (
            in_terminal(side, list(keys)) for side in self.sides
        )

        def clean(out: bytes) -> bytes:
            return re.sub(rb"txn \d{8}-\d{6}-[0-9a-f]{4}", b"txn X", out)

        self.assertEqual(clean(python_out), clean(rust_out))
        self.assertEqual(python_code, rust_code)
        files = [
            (side.home / ".config/apprc").read_text()
            + (side.home / ".config/othala/local.toml").read_text()
            for side in self.sides
        ]
        self.assertEqual(files[0], files[1])
        return rust_out, files[1], str(rust_code)

    def test_enter_keeps_yours_and_changes_nothing(self):
        out, files, code = self.ask(ENTER)
        self.assertIn(QUESTION.encode(), out)
        self.assertIn(
            b"> keep yours: mine\r\n  keep yours always\r\n  take ours: old", out
        )
        self.assertEqual(files, '[General]\nheld=mine\n[modules]\nenabled = ["m"]\n')
        self.assertEqual(code, "0")

    def test_the_second_choice_keeps_it_for_good(self):
        _, files, _ = self.ask(DOWN, ENTER)
        self.assertEqual(files, "[General]\nheld=mine\n" + KEPT)

    def test_up_wraps_to_the_third_which_takes_ours(self):
        _, files, _ = self.ask(UP, ENTER)
        self.assertEqual(files, '[General]\nheld=old\n[modules]\nenabled = ["m"]\n')

    def test_typing_filters_the_options(self):
        out, files, _ = self.ask(b"t", b"a", b"k", ENTER)
        self.assertIn(b"> take ours: old", out)
        self.assertEqual(files, '[General]\nheld=old\n[modules]\nenabled = ["m"]\n')

    def test_escape_cancels(self):
        out, files, code = self.ask(ESC)
        self.assertIn(b"<canceled>", out)
        self.assertIn(b"error: Operation was canceled by the user", out)
        self.assertEqual(code, "1")
        self.assertEqual(files, '[General]\nheld=mine\n[modules]\nenabled = ["m"]\n')

    def test_ctrl_c_interrupts(self):
        out, _, code = self.ask(CTRL_C)
        self.assertIn(b"error: Operation was interrupted by the user", out)
        self.assertEqual(code, "1")
