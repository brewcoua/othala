"""Change or restore the user's login shell using Rust's chsh operation."""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ...paths import Paths
from ...sysio import proc as _proc
from ..fs import TxnFs
from ..op import Action, TxnError
from .pkg import Builder, Reverter, _check, _text

ETC = Path("/etc")


def login_shell(paths: Paths) -> str | None:
    try:
        out = _proc.run(["getent", "passwd", str(paths.session.uid)])
    except _proc.ProcError:
        return None
    lines = out.lines()
    fields = lines[0].split(":") if out.code == 0 and lines else []
    return (fields[6] or None) if len(fields) > 6 else None


def listed(shell: str) -> bool:
    try:
        with (ETC / "shells").open("rb") as file:
            contents = file.read(64 << 10).decode(errors="replace")
    except OSError:
        return False
    return any(Path(line.strip()) == Path(shell) for line in contents.splitlines())


def _shell(value: object) -> str:
    if not isinstance(value, str) or not Path(value).is_absolute() or "\0" in value:
        raise ValueError("expected an absolute shell path")
    return value


def _change(shell: str) -> None:
    _check(["chsh", "-s", shell], stdin="inherit", output="inherit")


def chsh_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    shell = _shell(_text(spec, "shell"))

    def already_done() -> bool:
        if login_shell(fs.paths) == shell:
            return True
        if not listed(shell):
            raise TxnError(
                f"{shell} is not listed in /etc/shells, so chsh would refuse it"
            )
        if _proc.which("chsh") is None:
            raise TxnError("chsh is missing; set the login shell by hand")
        return False

    def apply(_: dict[str, Any]) -> str:
        _change(shell)
        return "log out and back in for it to take effect"

    def verify() -> None:
        current = login_shell(fs.paths)
        if current != shell:
            message = f"is still {current}" if current else "cannot be read back"
            raise TxnError(f"the login shell {message}")

    return Action(
        {"op": "chsh", "shell": shell},
        lambda: f"make {shell} the login shell",
        already_done,
        lambda _id, _index: {"undo": "value", "prev": login_shell(fs.paths)},
        apply,
        verify,
    )


def revert_chsh(
    fs: TxnFs, _id: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    _shell(op["shell"])
    if undo.get("undo") != "value":
        raise ValueError("expected previous login shell")
    prev = undo.get("prev")
    shell = None if prev is None else _shell(prev)

    def revert() -> None:
        if shell is not None and login_shell(fs.paths) != shell:
            _change(shell)

    return revert


BUILDERS: dict[str, Builder] = {"chsh": chsh_action}
REVERTERS: dict[str, Reverter] = {"chsh": revert_chsh}
