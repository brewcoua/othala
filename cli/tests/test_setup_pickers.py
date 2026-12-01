"""`setup`'s module and preset pickers in a pseudo-terminal: what Python draws is what the Rust CLI drew (recorded)."""

import re

from test_merge_prompt import in_terminal
from twin import Twin

ENTER, ESC, CTRL_C = b"\r", b"\x1b", b"\x03"
UP, DOWN, LEFT, RIGHT = b"\x1b[A", b"\x1b[B", b"\x1b[D", b"\x1b[C"


class SetupPickers(Twin):
    def setUp(self):
        super().setUp()
        for side in self.sides:
            side.make_checkout()
            side.write(".config/othala/local.toml", '[modules]\nenabled = ["foot"]\n')

    def ask(self, only: str, *keys: bytes) -> tuple[bytes, int]:
        """What both print for these keys, which must agree."""
        (recorded_code, recorded_out), (python_code, python_out) = (
            in_terminal(side, list(keys), ("setup", "--only", only))
            for side in (self.recorded, self.python)
        )

        def clean(out: bytes) -> bytes:
            out = re.sub(rb"setup-[\d-]+\.log", b"setup.log", out)
            out = re.sub(rb"\d{8}-\d{6}-[0-9a-f]{4}", b"<txn>", out)
            return re.sub(rb"/tmp/\S*?/(rust|python)/", b"<side>/", out)

        self.assertEqual(clean(python_out), clean(recorded_out))
        self.assertEqual(python_code, recorded_code)
        return recorded_out, recorded_code

    def test_modules_start_with_the_enabled_ones_ticked(self):
        out, _ = self.ask("modules", ESC)
        self.assertIn(b"? which modules does this machine use?", out)
        self.assertIn(b"[x] foot", out)
        self.assertIn(b"error: Operation was canceled by the user", out)

    def test_space_toggles_arrows_select_all_and_none_and_it_pages(self):
        out, _ = self.ask("modules", DOWN, b" ", DOWN, DOWN, b" ", RIGHT, LEFT, ESC)
        self.assertIn(b"v ", out)  # more below the page

    def test_end_and_filtering(self):
        self.ask("modules", b"\x1b[F", UP, b"b", b"a", ESC)

    def test_enter_ends_the_picker_and_the_summary_is_declined(self):
        out, _ = self.ask("modules", DOWN, b" ", ENTER, b"n", ENTER)
        self.assertIn(b"go ahead?", out)

    def test_the_preset_picker(self):
        out, _ = self.ask("theme", DOWN, ESC)
        self.assertIn(b"? which preset?", out)

    def test_a_preset_is_chosen(self):
        self.ask("theme", DOWN, ENTER)

    def test_ctrl_c(self):
        self.ask("modules", CTRL_C)
