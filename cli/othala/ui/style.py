"""Marks and styles, as Rust's src/ui/style.rs drew them."""

from .caps import Caps

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"

# mark: (UTF-8 glyph, ASCII glyph, escape)
MARKS = {
    "error": ("✗", "x", "\x1b[1m\x1b[31m"),
    "warn": ("!", "!", "\x1b[1m\x1b[33m"),
    "info": ("•", "*", "\x1b[34m"),
    "debug": ("·", ".", DIM),
    "skip": ("·", ".", DIM),
    "hint": ("→", ">", DIM),
    "plan": ("◌", "o", DIM),
    "reverted": ("↺", "<", "\x1b[33m"),
    "ok": ("✓", "+", "\x1b[32m"),
    "irreversible": ("⊘", "#", "\x1b[35m"),
    "unverified": ("~", "~", "\x1b[1m\x1b[33m"),
    "failed": ("✗", "x", "\x1b[1m\x1b[31m"),
    "blocked": ("✗", "x", "\x1b[1m\x1b[31m"),
    "revert-failed": ("‼", "!!", "\x1b[1m\x1b[5m\x1b[31m"),
}


def paint(caps: Caps, escape: str, text: str, reset: str = RESET) -> str:
    return f"{escape}{text}{reset}" if caps.color else text


def dim(caps: Caps, text: str) -> str:
    return paint(caps, DIM, text)


def glyph(caps: Caps, mark: str) -> str:
    utf8, ascii_, escape = MARKS[mark]
    return paint(caps, escape, utf8 if caps.utf8 else ascii_)
