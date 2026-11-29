"""Rust semver's version requirement grammar and matching rules."""

import re
from dataclasses import dataclass

_NUMBER = r"(?:0|[1-9][0-9]*)"
_WILDCARDS = ("*", "x", "X")
_COMPONENT = rf"(?:{_NUMBER}|[*xX])"
_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_SUFFIX = rf"(?:-(?P<pre>{_IDENTIFIERS}))?(?:\+(?P<build>{_IDENTIFIERS}))?"
_COMPARATOR = re.compile(
    rf"(?P<op>>=|<=|[=><~^])? *(?P<major>{_NUMBER})"
    rf"(?:\.(?P<minor>{_COMPONENT})(?:\.(?P<patch>{_COMPONENT}))?)?{_SUFFIX}"
)
_VERSION = re.compile(rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER}){_SUFFIX}")
_U64_MAX = "18446744073709551615"


def _number(text: str) -> int:
    if (len(text), text) > (len(_U64_MAX), _U64_MAX):
        raise ValueError("version number exceeds u64")
    return int(text)


def _prerelease_key(text: str) -> tuple[tuple[int, int, str], ...]:
    if not text:
        return ((2, 0, ""),)
    key = []
    for part in text.split("."):
        if part.isdigit():
            if len(part) > 1 and part.startswith("0"):
                raise ValueError("numeric prerelease identifier has a leading zero")
            # Numeric identifiers are unbounded, so compare their digit counts.
            key.append((0, len(part), part))
        else:
            key.append((1, 0, part))
    return tuple(key)


@dataclass(frozen=True)
class _Comparator:
    op: str
    numbers: tuple[int, ...]
    pre: str

    @classmethod
    def parse(cls, text: str) -> "_Comparator":
        match = _COMPARATOR.fullmatch(text)
        if match is None:
            raise ValueError("invalid comparator")
        op, major, minor, patch, pre, build = match.groups()
        parts = [part for part in (major, minor, patch) if part is not None]
        if minor in _WILDCARDS and patch is not None and patch not in _WILDCARDS:
            raise ValueError("unexpected number after wildcard")
        numbers = tuple(_number(part) for part in parts if part not in _WILDCARDS)
        if len(numbers) < 3 and (pre or build):
            raise ValueError("prerelease and build metadata require a full version")
        _prerelease_key(pre or "")
        if op is None:
            op = "*" if len(numbers) < len(parts) else "^"
        return cls(op, numbers, pre or "")

    def __str__(self) -> str:
        numbers = ".".join(map(str, self.numbers))
        if self.op == "*":
            return f"{numbers}.*"
        return f"{self.op}{numbers}" + (f"-{self.pre}" if self.pre else "")

    def matches(self, version: tuple[int, ...], pre: str) -> bool:
        width = len(self.numbers)
        prefix = version[:width]
        same_numbers = prefix == self.numbers
        exact = same_numbers and pre == self.pre
        if self.op in ("=", "*"):
            return exact

        if self.op == "^" and width < 3:
            # ^I accepts the same major; ^0.J locks the minor as well.
            if width == 1 or self.numbers[0] == 0:
                return same_numbers
            return version[0] == self.numbers[0] and prefix >= self.numbers

        current_pre = _prerelease_key(pre)
        required_pre = _prerelease_key(self.pre)
        if self.op in (">", ">="):
            return (
                prefix > self.numbers
                or (same_numbers and width == 3 and current_pre > required_pre)
                or (self.op == ">=" and exact)
            )
        if self.op in ("<", "<="):
            return (
                prefix < self.numbers
                or (same_numbers and width == 3 and current_pre < required_pre)
                or (self.op == "<=" and exact)
            )

        if self.op == "~":
            locked = min(width, 2)
        elif self.numbers[0]:
            locked = 1
        elif self.numbers[1]:
            locked = 2
        else:
            locked = 3
        return prefix[:locked] == self.numbers[:locked] and (
            prefix > self.numbers or (same_numbers and current_pre >= required_pre)
        )


@dataclass(frozen=True)
class VersionRequirement:
    """A comma-separated conjunction as accepted by Rust's semver crate."""

    _comparators: tuple[_Comparator, ...]

    @classmethod
    def parse(cls, text: str) -> "VersionRequirement":
        text = text.strip(" ")
        if text in _WILDCARDS:
            return cls(())
        parts = text.split(",", maxsplit=32)
        if len(parts) > 32:
            raise ValueError("excessive number of version comparators")
        return cls(tuple(_Comparator.parse(part.strip(" ")) for part in parts))

    def __str__(self) -> str:
        return ", ".join(map(str, self._comparators)) or "*"

    def matches(self, version: str) -> bool:
        match = _VERSION.fullmatch(version)
        if match is None:
            raise ValueError(f"{version!r} is not a semantic version")
        major, minor, patch, pre, _build = match.groups()
        numbers = tuple(map(_number, (major, minor, patch)))
        pre = pre or ""
        _prerelease_key(pre)
        return all(c.matches(numbers, pre) for c in self._comparators) and (
            not pre or any(c.pre and c.numbers == numbers for c in self._comparators)
        )
