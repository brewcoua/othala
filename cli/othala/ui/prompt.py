"""Prompts drawn the way Rust's `inquire` draws them (src/ui/prompt.rs): a menu (`Select`) and yes/no (`Confirm`).

Same keys, same frame, same escape sequences: the question, the options with
`>` on the highlighted one, a help line, then the answer where the menu was.
What it leaves out, because the menus asked are short: paging (`Select` pages
at 7 options), and `inquire`'s exact fuzzy scores; an option matches when the
typed text is a subsequence of it, and matches rank by how tightly they hold it.
"""

import contextlib
import os
import re
import select as _select
import sys
import termios
import tty
import unicodedata
from collections.abc import Callable, Generator, Iterator

from .caps import no_color

HELP = "↑↓ to move, enter to select, type to filter"
_PAGE = 7
_GREEN, _CYAN, _RED, _RED_LIGHT = 10, 14, 1, 9
# A segment of text and its colour: a 256-colour index, or None.
type Segment = tuple[str, int | None]
type Row = tuple[Segment, ...]


class PromptError(Exception):
    """The prompt ended without an answer."""


def _width(text: str) -> int:
    return sum(
        0
        if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me", "Cf")
        else 2
        if unicodedata.east_asian_width(c) in ("W", "F")
        else 1
        for c in text
    )


def _terminal_width() -> int:
    for fd in (2, 0, 1):
        try:
            return os.get_terminal_size(fd).columns or 65535
        except OSError:
            continue
    return 65535


class _Frame:
    """What one draw puts on the screen, a row at a time."""

    def __init__(self, width: int) -> None:
        self.width = width
        self.rows: list[Row] = []
        self.cursor: tuple[int, int] | None = None
        self._row: list[Segment] = []
        self._used = 0

    def write(self, text: str, color: int | None = None) -> None:
        current = ""
        for piece in re.split(r"(\x1b\[[0-9;]*m)", text):
            if piece.startswith("\x1b["):
                # An escape sequence in the text takes no room.
                current += piece
                continue
            for char in piece:
                if char == "\n":
                    self._push(current, color)
                    current = ""
                    self._finish()
                    continue
                size = _width(char)
                if size > max(self.width - self._used, 0):
                    self._push(current, color)
                    current = ""
                    self._finish()
                self._used += size
                current += char
        self._push(current, color)

    def _push(self, text: str, color: int | None) -> None:
        if text:
            self._row.append((text, color))

    def _finish(self) -> None:
        # A row with nothing on it is not a row: `inquire` drops it.
        if self._row:
            self.rows.append(tuple(self._row))
            self._row = []
            self._used = 0

    def finish(self) -> None:
        self._finish()

    def mark_cursor(self, offset: int) -> None:
        column = self._used + offset
        self.cursor = (len(self.rows) + column // self.width, column % self.width)


class _Screen:
    """Draws frames over each other, writing only the rows that changed."""

    def __init__(self, color: bool) -> None:
        self.color = color
        self.out: list[str] = []
        self.last = _Frame(1)
        self.at = (0, 0)  # row, column of the cursor
        self.drawn = False

    def emit(self, text: str) -> None:
        self.out.append(text)

    def flush(self) -> None:
        sys.stderr.flush()
        os.write(2, "".join(self.out).encode())
        self.out = []

    def _styled(self, segment: Segment) -> str:
        text, color = segment
        if color is None or not self.color:
            return text
        return f"\x1b[38;5;{color}m{text}\x1b[39m"

    def _move(self, row: int, column: int) -> None:
        here_row, here_column = self.at
        if here_row > row:
            self.emit(f"\x1b[{here_row - row}A")
        elif here_row < row:
            self.emit(f"\x1b[{row - here_row}B")
        if here_column > column:
            self.emit(f"\x1b[{here_column - column}D")
        elif here_column < column:
            self.emit(f"\x1b[{column - here_column}C")
        self.at = (row, column)

    def draw(self, frame: _Frame, *, empty_line: bool) -> None:
        frame.finish()
        count = max(len(self.last.rows), len(frame.rows))
        self.emit("\x1b[?25l")
        self._move(0, 0)
        for i in range(count):
            before = self.last.rows[i] if i < len(self.last.rows) else None
            now = frame.rows[i] if i < len(frame.rows) else None
            if before is not None and now is not None:
                if before != now:
                    self.emit("".join(self._styled(s) for s in now) + "\x1b[K")
            elif before is not None:
                self.emit("\x1b[2K")
            elif now is not None:
                self.emit("".join(self._styled(s) for s in now))
            self.emit("\r")
            self.at = (self.at[0], 0)
            if i + 1 < count:
                self.emit("\n")
                self.at = (self.at[0] + 1, 0)
        if empty_line:
            self.emit("\n")
            self.at = (self.at[0] + 1, 0)
        if frame.cursor is not None:
            self._move(*frame.cursor)
        self.emit("\x1b[?25h")
        self.flush()
        self.last = frame
        self.drawn = True

    def leave(self) -> None:
        if self.drawn:
            self._move(len(self.last.rows), 0)
        self.emit("\x1b[?25h")
        self.flush()


def _keys(data: bytes) -> Iterator[str]:
    """The keys in what a terminal sent: named ones, or the character typed."""
    text = data.decode(errors="replace")
    i = 0
    named = {
        "A": "up",
        "B": "down",
        "C": "right",
        "D": "left",
        "H": "home",
        "F": "end",
    }
    tilde = {"1": "home", "3": "delete", "4": "end", "5": "pageup", "6": "pagedown"}
    while i < len(text):
        c = text[i]
        if c == "\x1b":
            if text.startswith("\x1b[200~", i):
                end = text.find("\x1b[201~", i)
                end = len(text) if end < 0 else end
                yield from text[i + 6 : end]
                i = end + 6
                continue
            match = re.match(r"\x1b(?:\[|O)(\d*)(?:;(\d+))?([A-Za-z~])", text[i:])
            if match is None:
                # Alt with a key is that key; Esc alone is Esc.
                if i + 1 == len(text):
                    yield "escape"
                else:
                    yield text[i + 1]
                i += 2
                continue
            number, modifier, final = match.groups()
            key = tilde.get(number, "") if final == "~" else named.get(final, "")
            if key:
                ctrl = modifier is not None and (int(modifier) - 1) & 4
                yield f"ctrl-{key}" if ctrl else key
            i += match.end()
            continue
        i += 1
        if c in "\r\n":
            yield "enter"
        elif c == "\x7f":
            yield "backspace"
        elif c == "\t":
            yield "tab"
        elif "\x01" <= c <= "\x1a":
            yield f"ctrl-{chr(ord(c) + 96)}"
        else:
            yield c


def _read() -> bytes:
    data = os.read(0, 1024)
    if not data:
        raise PromptError("Operation was canceled by the user")
    # A longer sequence arrives in pieces over a slow line.
    while data.endswith(b"\x1b") or data.count(b"\x1b[200~") > data.count(b"\x1b[201~"):
        ready, _, _ = _select.select([0], [], [], 0.05)
        if not ready:
            break
        chunk = os.read(0, 1024)
        if not chunk:
            break
        data += chunk
    return data


def _alnum(char: str) -> bool:
    return char.isalnum()


def _previous_word(text: str, cursor: int) -> int:
    seen = False
    for at in range(cursor - 1, -1, -1):
        if _alnum(text[at]):
            seen = True
        elif seen:
            return at + 1
    return 0


def _next_word(text: str, cursor: int) -> int:
    seen = False
    for at in range(cursor, len(text)):
        if _alnum(text[at]):
            seen = True
        elif seen:
            return at
    return len(text)


def _score(typed: str, option: str) -> int | None:
    """Whether `typed` is a subsequence of `option`, and how tightly it holds."""
    if not typed:
        return 0
    smart = typed != typed.lower()
    haystack = option if smart else option.lower()
    at, score, last = 0, 0, -2
    for char in typed:
        found = haystack.find(char, at)
        if found < 0:
            return None
        score += 16 - min(found - at, 8) + (8 if found == last + 1 else 0)
        at, last = found + 1, found
    return score


def _edit(key: str, typed: str, cursor: int) -> tuple[str, int] | None:
    """The text field after `key`, or None when the key is not one it handles."""
    if key in ("backspace", "ctrl-h") and cursor:
        return typed[: cursor - 1] + typed[cursor:], cursor - 1
    if key == "ctrl-u" and cursor:
        return typed[cursor:], 0
    if key == "ctrl-k" and cursor < len(typed):
        return typed[:cursor], cursor
    if key == "ctrl-w" and cursor:
        start = _previous_word(typed, cursor)
        return typed[:start] + typed[cursor:], start
    if key == "delete" and cursor < len(typed):
        return typed[:cursor] + typed[cursor + 1 :], cursor
    if key == "ctrl-delete":
        return typed[:cursor] + typed[_next_word(typed, cursor) :], cursor
    if key == "left" and cursor:
        return typed, cursor - 1
    if key == "ctrl-left":
        return typed, _previous_word(typed, cursor)
    if key == "right" and cursor < len(typed):
        return typed, cursor + 1
    if key == "ctrl-right":
        return typed, _next_word(typed, cursor)
    if key in ("home", "ctrl-a"):
        return typed, 0
    if key in ("end", "ctrl-e"):
        return typed, len(typed)
    if len(key) == 1 and key >= " ":
        return typed[:cursor] + key + typed[cursor:], cursor + 1
    return None


@contextlib.contextmanager
def _session() -> Generator[_Screen]:
    """Raw mode and bracketed paste on; the cursor left under the last frame."""
    screen = _Screen(not no_color())
    try:
        saved = termios.tcgetattr(0)
    except termios.error as exc:
        raise PromptError(f"stdin is not a terminal: {exc}") from exc
    tty.setraw(0, termios.TCSADRAIN)
    try:
        screen.emit("\x1b[?2004h")
        try:
            yield screen
        finally:
            screen.leave()
            os.write(2, b"\x1b[?2004l")
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, saved)


def _canceled(screen: _Screen, question: str) -> PromptError:
    frame = _Frame(_terminal_width())
    frame.write("?", _GREEN)
    frame.write(f" {question} ")
    frame.write("<canceled>", _RED)
    frame.write("\n")
    screen.draw(frame, empty_line=True)
    return PromptError("Operation was canceled by the user")


def _answered(screen: _Screen, question: str, answer: str) -> None:
    frame = _Frame(_terminal_width())
    frame.write(">" if screen.color else "?", _GREEN)
    frame.write(f" {question} ")
    frame.write(answer, _CYAN)
    frame.write("\n")
    screen.draw(frame, empty_line=True)


def _list(
    frame: _Frame, rows: list[str], highlighted: int, checked: list[bool] | None
) -> None:
    """The visible page of options: `>` on the highlighted one, `^` and `v` where it scrolls."""
    total = len(rows)
    if total <= _PAGE:
        start, end, at = 0, total, highlighted
    elif highlighted < _PAGE // 2:
        start, end, at = 0, _PAGE, highlighted
    elif total - highlighted - 1 < _PAGE // 2:
        start, end = total - _PAGE, total
        at = highlighted - start
    else:
        start = highlighted - _PAGE // 2
        end, at = start + _PAGE, _PAGE // 2
    for place, row in enumerate(rows[start:end]):
        if place == at:
            frame.write(">", _CYAN)
        elif place == 0 and start > 0:
            frame.write("^")
        elif place + 1 == end - start and end < total:
            frame.write("v")
        else:
            frame.write(" ", _CYAN)
        frame.write(" ")
        if checked is not None:
            ticked = checked[start + place]
            frame.write(
                "[x]" if ticked else "[ ]",
                _CYAN if place == at else _GREEN if ticked else None,
            )
            frame.write(" ")
        frame.write(row, _CYAN if place == at else None)
        frame.write("\n")


def _help(frame: _Frame, text: str) -> None:
    frame.write("[", _CYAN)
    frame.write(text, _CYAN)
    frame.write("]", _CYAN)
    frame.write("\n")


def confirm(question: str, default: bool) -> bool:
    """Yes or no, as `inquire::Confirm` asks it; Enter takes the default."""
    typed, cursor = "", 0
    error = ""
    with _session() as screen:
        redraw = True
        while True:
            if redraw:
                frame = _Frame(_terminal_width())
                if error:
                    frame.write("#", _RED_LIGHT)
                    frame.write(" ")
                    frame.write(error, _RED_LIGHT)
                    frame.write("\n")
                frame.write("?", _GREEN)
                frame.write(f" {question} ")
                frame.write("(Y/n)" if default else "(y/N)")
                frame.write(" ")
                frame.mark_cursor(_width(typed[:cursor]))
                frame.write(typed + " " if cursor == len(typed) else typed)
                frame.write("\n")
                screen.draw(frame, empty_line=False)
                redraw = False
            for key in _keys(_read()):
                if key in ("enter", "ctrl-j"):
                    word = typed.lower()
                    if not typed:
                        answer = default
                    elif len(typed) <= 3 and word in ("y", "yes", "n", "no"):
                        answer = word[0] == "y"
                    else:
                        error = "Invalid answer, try typing 'y' for yes or 'n' for no"
                        redraw = True
                        continue
                    _answered(screen, question, "Yes" if answer else "No")
                    return answer
                if key in ("escape", "ctrl-g", "ctrl-d"):
                    raise _canceled(screen, question)
                if key == "ctrl-c":
                    raise PromptError("Operation was interrupted by the user")
                edited = _edit(key, typed, cursor)
                if edited is not None:
                    redraw |= edited != (typed, cursor)
                    typed, cursor = edited


def _ranked(typed: str, options: list[str]) -> list[int]:
    ranked = [
        (index, score)
        for index, option in enumerate(options)
        if (score := _score(typed, option)) is not None
    ]
    ranked.sort(key=lambda pair: -pair[1])
    return [index for index, _ in ranked]


def select(question: str, options: list[str], default: int = 0) -> int:
    """The index of the option picked in a terminal; raises PromptError when there is none."""
    typed, cursor = "", 0
    shown = list(range(len(options)))
    highlighted = default
    with _session() as screen:
        redraw = True
        while True:
            if redraw:
                frame = _Frame(_terminal_width())
                frame.write("?", _GREEN)
                frame.write(f" {question} ")
                frame.mark_cursor(_width(typed[:cursor]))
                frame.write(typed + " " if cursor == len(typed) else typed)
                frame.write("\n")
                _list(frame, [options[i] for i in shown], highlighted, None)
                _help(frame, HELP)
                screen.draw(frame, empty_line=False)
                redraw = False
            for key in _keys(_read()):
                if key in ("enter", "ctrl-j"):
                    if highlighted < len(shown):
                        _answered(screen, question, options[shown[highlighted]])
                        return shown[highlighted]
                    redraw = True
                elif key in ("escape", "ctrl-g", "ctrl-d"):
                    raise _canceled(screen, question)
                elif key == "ctrl-c":
                    raise PromptError("Operation was interrupted by the user")
                elif key in ("up", "ctrl-p", "down", "ctrl-n"):
                    step = -1 if key in ("up", "ctrl-p") else 1
                    moved = (highlighted + step) % len(shown) if shown else 0
                    redraw |= moved != highlighted
                    highlighted = moved
                elif key in ("pageup", "home", "pagedown", "end"):
                    last = max(len(shown) - 1, 0)
                    moved = {
                        "pageup": max(highlighted - _PAGE, 0),
                        "home": 0,
                        "pagedown": min(highlighted + _PAGE, last),
                        "end": last,
                    }[key]
                    redraw |= moved != highlighted
                    highlighted = moved
                elif (edited := _edit(key, typed, cursor)) is not None:
                    redraw |= edited != (typed, cursor)
                    changed = edited[0] != typed
                    typed, cursor = edited
                    if changed:
                        now = _ranked(typed, options)
                        if now != shown:
                            shown, highlighted = now, 0


MULTI_HELP = "↑↓ to move, space to select one, → to all, ← to none, type to filter"


def multi_select(
    question: str, options: list[str], ticked: list[int] | None = None
) -> list[int]:
    """The indices ticked, ascending, as `inquire::MultiSelect` asks for them."""
    typed, cursor = "", 0
    shown = list(range(len(options)))
    highlighted = 0
    checked = set(ticked or ())
    with _session() as screen:
        redraw = True
        while True:
            if redraw:
                frame = _Frame(_terminal_width())
                frame.write("?", _GREEN)
                frame.write(f" {question} ")
                frame.mark_cursor(_width(typed[:cursor]))
                frame.write(typed + " " if cursor == len(typed) else typed)
                frame.write("\n")
                _list(
                    frame,
                    [options[i] for i in shown],
                    highlighted,
                    [i in checked for i in shown],
                )
                _help(frame, MULTI_HELP)
                screen.draw(frame, empty_line=False)
                redraw = False
            for key in _keys(_read()):
                if key in ("enter", "ctrl-j"):
                    picked = sorted(checked)
                    _answered(screen, question, ", ".join(options[i] for i in picked))
                    return picked
                if key in ("escape", "ctrl-g", "ctrl-d"):
                    raise _canceled(screen, question)
                if key == "ctrl-c":
                    raise PromptError("Operation was interrupted by the user")
                if key in ("up", "ctrl-p", "down", "ctrl-n"):
                    step = -1 if key in ("up", "ctrl-p") else 1
                    moved = (highlighted + step) % len(shown) if shown else 0
                elif key in ("pageup", "home", "pagedown", "end"):
                    last = max(len(shown) - 1, 0)
                    moved = {
                        "pageup": max(highlighted - _PAGE, 0),
                        "home": 0,
                        "pagedown": min(highlighted + _PAGE, last),
                        "end": last,
                    }[key]
                elif key == " ":
                    if highlighted < len(shown):
                        checked ^= {shown[highlighted]}
                        redraw = True
                    continue
                elif key in ("right", "left"):
                    checked = set(shown) if key == "right" else set()
                    redraw = True
                    continue
                elif (edited := _edit(key, typed, cursor)) is not None:
                    redraw |= edited != (typed, cursor)
                    changed = edited[0] != typed
                    typed, cursor = edited
                    if changed:
                        now = _ranked(typed, options)
                        if now != shown:
                            shown, highlighted = now, 0
                    continue
                else:
                    continue
                redraw |= moved != highlighted
                highlighted = moved


def text(
    question: str,
    default: str = "",
    *,
    validator: Callable[[str], str | None] | None = None,
) -> str:
    """Single-line text input; Enter takes `default` when empty."""
    typed, cursor = "", 0
    error = ""
    with _session() as screen:
        redraw = True
        while True:
            if redraw:
                frame = _Frame(_terminal_width())
                if error:
                    frame.write("#", _RED_LIGHT)
                    frame.write(" ")
                    frame.write(error, _RED_LIGHT)
                    frame.write("\n")
                frame.write("?", _GREEN)
                frame.write(f" {question} ")
                if default:
                    frame.write(f"({default}) ")
                frame.mark_cursor(_width(typed[:cursor]))
                frame.write(typed + " " if cursor == len(typed) else typed)
                frame.write("\n")
                screen.draw(frame, empty_line=False)
                redraw = False
            for key in _keys(_read()):
                if key in ("enter", "ctrl-j"):
                    value = typed if typed != "" else default
                    if validator is not None:
                        problem = validator(value)
                        if problem is not None:
                            error = problem
                            redraw = True
                            continue
                    _answered(screen, question, value)
                    return value
                if key in ("escape", "ctrl-g", "ctrl-d"):
                    raise _canceled(screen, question)
                if key == "ctrl-c":
                    raise PromptError("Operation was interrupted by the user")
                edited = _edit(key, typed, cursor)
                if edited is not None:
                    redraw |= edited != (typed, cursor)
                    typed, cursor = edited


def _password_once(question: str, *, allow_empty: bool) -> str:
    typed, cursor = "", 0
    error = ""
    with _session() as screen:
        redraw = True
        while True:
            if redraw:
                frame = _Frame(_terminal_width())
                if error:
                    frame.write("#", _RED_LIGHT)
                    frame.write(" ")
                    frame.write(error, _RED_LIGHT)
                    frame.write("\n")
                frame.write("?", _GREEN)
                frame.write(f" {question} ")
                masked = "*" * len(typed)
                frame.mark_cursor(cursor)
                frame.write(masked + " " if cursor == len(typed) else masked)
                frame.write("\n")
                screen.draw(frame, empty_line=False)
                redraw = False
            for key in _keys(_read()):
                if key in ("enter", "ctrl-j"):
                    if not typed and not allow_empty:
                        error = "Value cannot be empty"
                        redraw = True
                        continue
                    _answered(screen, question, "********" if typed else "<empty>")
                    return typed
                if key in ("escape", "ctrl-g", "ctrl-d"):
                    raise _canceled(screen, question)
                if key == "ctrl-c":
                    raise PromptError("Operation was interrupted by the user")
                edited = _edit(key, typed, cursor)
                if edited is not None:
                    redraw |= edited != (typed, cursor)
                    typed, cursor = edited


def password(
    question: str,
    *,
    confirm_question: str | None = None,
    allow_empty: bool = False,
) -> str:
    """Masked password input, optionally repeated until both entries match."""
    while True:
        first = _password_once(question, allow_empty=allow_empty)
        if confirm_question is None:
            return first
        second = _password_once(confirm_question, allow_empty=allow_empty)
        if first == second:
            return first
        sys.stderr.write("Passwords did not match, try again\n")
        sys.stderr.flush()
