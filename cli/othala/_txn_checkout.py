"""The Rust `clone` and `fast_forward` journal operations."""

import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ._txn_fs import TxnFs, show_path
from ._txn_op import Action, TxnError
from ._txn_pkg import Builder, Reverter, _check, _text
from .paths import Paths

GIT = ("git", "-c", "core.hooksPath=/dev/null")
_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def git(directory: str | Path, *args: str) -> list[str]:
    return [*GIT, "-C", str(directory), *args]


def head(directory: str | Path) -> str:
    result = _check(git(directory, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"))
    return result.stdout.decode(errors="replace").strip()


def destination(paths: Paths) -> Path:
    return Path(paths.data) / "checkout"


def _checkout(spec: Mapping[str, Any]) -> None:
    if spec.get("checkout", "config") != "config":
        raise ValueError("expected the config checkout")


def _commits(spec: Mapping[str, Any]) -> tuple[str, str]:
    _checkout(spec)
    source, target = _text(spec, "from"), _text(spec, "to")
    if not (_COMMIT.fullmatch(source) and _COMMIT.fullmatch(target)):
        raise ValueError("expected full Git commit IDs")
    return source, target


def clone_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    _checkout(spec)
    url = _text(spec, "url")
    dest = destination(fs.paths)
    shown = show_path(dest, fs.paths.home)

    def already_done() -> bool:
        if fs.paths.managed_checkout is not None:
            return True
        if dest.exists() or dest.is_symlink():
            raise TxnError(
                f"{shown} exists and is not a managed checkout",
                "move it aside, or finish the source installation",
            )
        if not url.startswith(("https://", "git@", "ssh://")):
            raise TxnError(f"refusing to clone from {url}: use https or ssh")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(
            [*GIT, "clone", "--quiet", "--", url, str(dest)],
            stdin="inherit",
            output="inherit",
        )

    def verify() -> None:
        head(dest)

    return Action(
        {"op": "clone", "checkout": "config", "url": url},
        lambda: f"clone {url} into {shown}",
        already_done,
        lambda _id, _index: {"undo": "nothing"},
        apply,
        verify,
    )


def fast_forward_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    source, target = _commits(spec)
    directory = fs.paths.managed_checkout
    if directory is None:
        raise ValueError("fast-forward requires the managed checkout")

    def already_done() -> bool:
        current = head(directory)
        if current == target:
            return True
        if current != source:
            raise TxnError(f"the managed checkout moved to {current[:12]} meanwhile")
        return False

    def apply(_: dict[str, Any]) -> None:
        _check(git(directory, "merge", "--ff-only", "--quiet", target))

    def verify() -> None:
        current = head(directory)
        if current != target:
            raise TxnError(
                f"the managed checkout is at {current[:12]} after the fast-forward, not {target[:12]}"
            )

    return Action(
        {"op": "fast_forward", "checkout": "config", "from": source, "to": target},
        lambda: f"fast-forward the managed checkout {source[:12]} → {target[:12]}",
        already_done,
        lambda _id, _index: {"undo": "value", "prev": source},
        apply,
        verify,
    )


def revert_fast_forward(
    fs: TxnFs, _id: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    source, target = _commits(op)
    if undo != {"undo": "value", "prev": source}:
        raise ValueError("invalid previous commit")
    # A Rust journal made before the migration still names the original config checkout.
    directory = fs.paths.managed_checkout or fs.paths.root

    def revert() -> None:
        if not (Path(directory) / ".git").exists():
            raise TxnError(f"{directory} is not a git checkout")
        current = head(directory)
        if current == source:
            return
        if current != target:
            raise TxnError(
                f"the checkout moved to {current[:12]} since the fast-forward; leaving it alone"
            )
        _check(git(directory, "reset", "--keep", "--quiet", source))

    return revert


def revert_clone(
    _fs: TxnFs, _id: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    _checkout(op)
    _text(op, "url")
    if undo != {"undo": "nothing"}:
        raise ValueError("invalid clone undo record")
    # Rust leaves a completed clone in place; it is needed by every later step.
    return lambda: None


BUILDERS: dict[str, Builder] = {
    "clone": clone_action,
    "fast_forward": fast_forward_action,
}
REVERTERS: dict[str, Reverter] = {
    "clone": revert_clone,
    "fast_forward": revert_fast_forward,
}
