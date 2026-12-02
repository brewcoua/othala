"""Errors every layer can raise."""

from .paths import PathError


class UsageError(PathError):
    """A mistake in the arguments the parser could not catch; it exits 2."""
