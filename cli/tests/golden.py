"""Output recorded from the Rust CLI this one replaced.

The tests of tests/twin.py and tests/_twin.py were written against two programs
that had to agree. The other program is now a file, tests/golden/<module>.txt: for
each test, in call order, what `run`, `calls`, `tree`, `journals` and
`journal_ids` returned on its side, and what other values (terminal sessions,
reports) a test took from it. `Replay` hands those back, so a test still compares
what Python does with what was recorded, and runs nothing for the other side.

A file tree is recorded as a hash per entry; `Digest` compares equal to the
`(mode, content)` pair a live side returns.
"""

import ast
import hashlib
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent / "golden"
RECORDED = ("run", "calls", "tree", "journals", "journal_ids")


def digest(content) -> str | None:
    if content is None:
        return None
    if isinstance(content, str):
        content = content.encode()
    elif not isinstance(content, bytes):
        content = repr(content).encode()
    return hashlib.sha1(content).hexdigest()[:10]


class Digest(tuple):
    """(mode, hash of content) of a tree entry; equal to the live (mode, content)."""

    def __eq__(self, other):
        if isinstance(other, Digest):
            return tuple.__eq__(self, other)
        if isinstance(other, tuple) and len(other) == 2:
            return self[0] == other[0] and self[1] == digest(other[1])
        return NotImplemented

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    __hash__ = tuple.__hash__


def _key(test: unittest.TestCase, recorded_as: str | None) -> str:
    """One per recorded side a test builds: a test may build several."""
    n = getattr(test, "_golden_sides", 0)
    setattr(test, "_golden_sides", n + 1)  # noqa: B010
    return f"{recorded_as or test.id()}:{n}"


def _log(test: unittest.TestCase, recorded_as: str | None) -> tuple[str, dict]:
    key = _key(test, recorded_as)
    path = DIR / f"{type(test).__module__}.txt"
    log = ast.literal_eval(path.read_text()).get(key) if path.is_file() else None
    if log is None:
        raise AssertionError(f"no golden output recorded for {key}")
    return key, log


def _undelta(value, previous):
    """A tree or a list is stored as its difference from the one before it."""
    if not (isinstance(value, tuple) and value and value[0] in ("tree+", "list+")):
        return value
    kind, changed, rest = value
    if kind == "tree+":
        merged = {**(previous or {}), **changed}
        for path in rest:
            merged.pop(path, None)
        return merged
    return (previous or [])[:changed] + rest


class Log:
    """Values a test takes, in order, from the recording.

    `recorded_as` is the id the recording was made under, for a test that is one
    part of what was recorded as a single test; `skip` then passes the values of
    the parts before it.
    """

    def __init__(self, test: unittest.TestCase, recorded_as: str | None = None):
        self._key, self._log = _log(test, recorded_as)
        self._used: dict[str, int] = {}
        self._previous: dict[str, object] = {}

    def skip(self, name: str, count: int) -> None:
        self._used[name] = self._used.get(name, 0) + count

    def take(self, name: str, tree: bool = False):
        index = self._used.get(name, 0)
        values = self._log.get(name, [])
        if index >= len(values):
            raise AssertionError(f"{self._key}: no golden {name} number {index + 1}")
        self._used[name] = index + 1
        value = _undelta(values[index], self._previous.get(name))
        self._previous[name] = value
        return {p: Digest(e) for p, e in value.items()} if tree else value


class Replay(Log):
    """The recorded side of a twin test: the methods of a live `Side`."""

    def __init__(self, test: unittest.TestCase, result):
        super().__init__(test)
        self._result = result

    def run(self, *args, **kwargs):
        return self._result(*self.take("run"))

    def calls(self, *args, **kwargs):
        return self.take("calls")

    def tree(self, *args, **kwargs):
        return self.take("tree", tree=True)

    def journals(self, *args, **kwargs):
        return self.take("journals")

    def journal_ids(self, *args, **kwargs):
        return self.take("journal_ids")
