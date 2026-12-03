"""Whether output takes colour and UTF-8 glyphs: one decision for every stream."""

import os
import sys
from dataclasses import dataclass


def no_color() -> bool:
    """`NO_COLOR` set to anything but the empty string (no-color.org)."""
    return bool(os.environ.get("NO_COLOR"))


@dataclass(frozen=True)
class Caps:
    color: bool
    utf8: bool
    # `always` or a forced colour: stdout takes colour even when it is no terminal.
    forced: bool = False

    @classmethod
    def detect(cls, choice: str = "auto") -> "Caps":
        """For stderr: `NO_COLOR`, then `--color` or `OTHALA_COLOR`, then a forced colour, then a terminal."""
        env = os.environ
        if choice == "auto" and env.get("OTHALA_COLOR") in ("always", "never"):
            choice = env["OTHALA_COLOR"]
        forced = (env.get("CLICOLOR_FORCE") or env.get("FORCE_COLOR") or "0") != "0"
        terminal = env.get("TERM") not in (None, "", "dumb") and sys.stderr.isatty()
        color = not no_color() and (
            choice == "always" or (choice == "auto" and (forced or terminal))
        )
        locale = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
        utf8 = "utf8" in locale.lower().replace("-", "")
        return cls(color, utf8, color and (choice == "always" or forced))

    def stdout(self) -> "Caps":
        """For stdout, which must also be a terminal unless colour was forced."""
        return Caps(self.color and (self.forced or sys.stdout.isatty()), self.utf8)


PLAIN = Caps(False, False)
