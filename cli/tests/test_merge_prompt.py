"""`link` asking about a hand-edited key, in a pseudo-terminal: what Python draws is what the Rust CLI drew (recorded).

The keys are sent one at a time, as a person types them, and the whole
terminal output is compared with the recording (colour off, which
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

import golden
from twin import Side, Twin

APP = "[General]\nheld=old\n"
QUESTION = "? ~/.config/apprc [General] held was changed by hand"
KEPT = (
    '[modules]\nenabled = ["m"]\n\n[merge.keep]\n".config/apprc" = ["[General] held"]\n'
)
UP, DOWN, ENTER, ESC, CTRL_C = b"\x1b[A", b"\x1b[B", b"\r", b"\x1b", b"\x03"


def in_terminal(
    side: Side | golden.Replay,
    keys: list[bytes],
    args: tuple[str, ...] = ("link",),
    *,
    ci: bool = False,
) -> tuple[int, bytes]:
    """`link` (or `args`) with a terminal for stdin and stderr; the keys sent after each pause."""
    if isinstance(side, golden.Replay):
        code, out = side.take("pty")
        return code, out
    env = {k: v for k, v in side.env.items() if ci or k != "CI"}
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

    def drain() -> bool:
        """Read what is there; whether the terminal is still open."""
        nonlocal out
        while select.select([master], [], [], 0)[0]:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return False
            if not chunk:
                return False
            out += chunk
        return True

    def settle(since: int) -> None:
        """Return once the process exited, or sits in a read of the terminal that it
        reached after `since` (its count of context switches when the last key went in)."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            before = len(out)
            if select.select([master], [], [], 0.005)[0] and not drain():
                return
            if process.poll() is not None:
                drain()
                return
            if len(out) == before and _waiting_for_a_key(process.pid, since):
                drain()
                return

    try:
        settle(-1)
        for key in keys:
            since = _switches(process.pid)
            os.write(master, key)
            settle(since)
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise AssertionError(f"still waiting for a key: {out!r}") from None
        drain()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
    return process.returncode, out


def _switches(pid: int) -> int:
    """How often the process has gone to sleep: a key it has dealt with moves this on."""
    try:
        with open(f"/proc/{pid}/status") as status:
            for line in status:
                if line.startswith("voluntary_ctxt_switches"):
                    return int(line.split()[1])
    except OSError:
        pass
    return -1


def _waiting_for_a_key(pid: int, since: int) -> bool:
    """Asleep in a blocking read of the terminal, after going through `since`."""
    try:
        with open(f"/proc/{pid}/wchan") as wchan:
            return wchan.read() == "wait_woken" and _switches(pid) > since
    except OSError:
        return False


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
        """What is printed for these keys, as recorded; and the files left."""
        (recorded_code, recorded_out), (python_code, python_out) = (
            in_terminal(side, list(keys)) for side in (self.recorded, self.python)
        )

        def clean(out: bytes) -> bytes:
            return re.sub(rb"txn \d{8}-\d{6}-[0-9a-f]{4}", b"txn X", out)

        self.assertEqual(clean(python_out), clean(recorded_out))
        self.assertEqual(python_code, recorded_code)
        files = (self.python.home / ".config/apprc").read_text() + (
            self.python.home / ".config/othala/local.toml"
        ).read_text()
        return recorded_out, files, str(recorded_code)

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
