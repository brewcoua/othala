"""A yes/no question in a pseudo-terminal: Rust's `Confirm` and Python's draw the same bytes.

`txn rollback <id>` of a committed transaction asks, default No, on both sides.
"""

import json
import re

from test_merge_prompt import in_terminal
from twin import Twin

ENTER, ESC, CTRL_C, BACKSPACE = b"\r", b"\x1b", b"\x03", b"\x7f"


class ConfirmPrompt(Twin):
    def setUp(self):
        super().setUp()
        for side in self.sides:
            side.make_checkout(
                {
                    "modules/tools/m/module.json": json.dumps(
                        {"label": "M", "description": "d"}
                    ),
                    "modules/tools/m/home/.config/m.conf": "x\n",
                }
            )
            side.write(".config/othala/local.toml", '[modules]\nenabled = ["m"]\n')
            side.run("link")

    def ask(self, *keys: bytes) -> tuple[bytes, int, bool]:
        """What both print for these keys, which must agree; and whether it was rolled back."""
        results = [
            in_terminal(side, list(keys), ("txn", "rollback", side.journal_ids()[0]))
            for side in self.sides
        ]

        def clean(out: bytes) -> bytes:
            return re.sub(rb"\d{8}-\d{6}-[0-9a-f]{4}", b"<txn>", out)

        (rust_code, rust_out), (python_code, python_out) = results
        self.assertEqual(clean(python_out), clean(rust_out))
        self.assertEqual(python_code, rust_code)
        undone = [
            not (side.home / ".config/m.conf").is_symlink() for side in self.sides
        ]
        self.assertEqual(undone[0], undone[1])
        return rust_out, rust_code, undone[0]

    def test_enter_takes_the_default_no(self):
        out, code, undone = self.ask(ENTER)
        self.assertIn(b"(othala link) (y/N)  ", out)
        self.assertIn(b"No", out)
        self.assertEqual((code, undone), (1, False))

    def test_y_says_yes(self):
        out, code, undone = self.ask(b"y", ENTER)
        self.assertIn(b"Yes", out)
        self.assertEqual((code, undone), (0, True))

    def test_words_and_case_are_read_and_backspace_edits(self):
        self.assertTrue(self.ask(b"Y", b"E", b"s", ENTER)[2])

    def test_an_invalid_answer_is_told_and_asked_again(self):
        out, code, undone = self.ask(b"x", ENTER, BACKSPACE, b"n", ENTER)
        self.assertIn(b"# Invalid answer, try typing 'y' for yes or 'n' for no", out)
        self.assertEqual((code, undone), (1, False))

    def test_escape_cancels_and_ctrl_c_interrupts(self):
        out, code, _ = self.ask(ESC)
        self.assertIn(b"<canceled>", out)
        self.assertEqual(code, 1)

    def test_ctrl_c_interrupts(self):
        out, code, _ = self.ask(CTRL_C)
        self.assertIn(b"Operation was interrupted by the user", out)
        self.assertEqual(code, 1)
