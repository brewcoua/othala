"""Fail fast when a test would reach the real home directory or a real package manager.

Importing this module (tests/test_guard.py does) arms two checks for the whole
test run:

- `Paths.from_env()` raises if it resolves anything under the real home, which
  is what `HOME` held when the run started and what the password database says.
- Starting an othala process (`python -m othala`, or the Rust binary) raises when
  its environment is not explicit: `HOME` and every `XDG_*` directory must sit
  outside the real home, and for a command that changes the machine, `PATH` must
  not find a real sudo, package manager or downloader.

A test that needs a program on `PATH` puts a stub of it first (see
tests/stubs.py) and leaves the rest of the real `PATH` alone only for programs
that cannot change the machine.
"""

import os
import pwd
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence

_TMP = os.path.realpath(tempfile.gettempdir())
REAL_HOMES = {
    real
    for home in (pwd.getpwuid(os.getuid()).pw_dir, os.environ.get("HOME", ""))
    if home
    # A run that already sits in a temporary HOME is the safe case, not the real one.
    and not (real := os.path.realpath(home)).startswith(_TMP + os.sep)
}
# What a command that changes the machine must never find on its own.
DANGEROUS = (
    "sudo",
    "pacman",
    "paru",
    "yay",
    "dnf",
    "rpm",
    "npm",
    "pnpm",
    "git",
    "curl",
    "wget",
    "systemctl",
    "gpg",
    "snapper",
    "chsh",
    "makepkg",
    "nvim",
    "tmux",
    "kpackagetool6",
    "plasma-apply-lookandfeel",
)
# The commands that install software; `module add|rm` is the one with a subcommand.
INSTALLING = frozenset({"sync", "setup", "bootstrap", "update", "repo"})


class RealMachine(AssertionError):
    pass


def under_real_home(path: str) -> bool:
    real = os.path.realpath(path)
    return any(real == home or real.startswith(home + os.sep) for home in REAL_HOMES)


def check_paths(paths: object) -> None:
    for field in ("home", "config", "state", "data", "cache", "config_home"):
        value = getattr(paths, field)
        if under_real_home(value) and not _inside_tmp(value):
            raise RealMachine(f"Paths.{field} is {value}, under the real home")


def _inside_tmp(path: str) -> bool:
    real = os.path.realpath(path)
    return real == _TMP or real.startswith(_TMP + os.sep)


def check_env(argv: Sequence[str], env: Mapping[str, str]) -> None:
    for name, value in env.items():
        owned = (
            name == "HOME" or name.startswith("XDG_")
        ) and name != "XDG_RUNTIME_DIR"
        if owned and value and under_real_home(value) and not _inside_tmp(value):
            raise RealMachine(f"{name}={value} is under the real home: {argv}")
    if "HOME" not in env:
        raise RealMachine(f"an othala process without HOME in its environment: {argv}")
    if installs(argv):
        for tool in DANGEROUS:
            found = shutil.which(tool, path=env.get("PATH", ""))
            if found and not _inside_tmp(found):
                raise RealMachine(
                    f"PATH finds the real {tool} ({found}) for {argv}; put a stub first"
                )


def installs(argv: Sequence[str]) -> bool:
    start = argv.index("othala") + 1 if "othala" in argv else 1
    words = [a for a in argv[start:] if not a.startswith("-")]
    if words[:1] and words[0] in INSTALLING:
        return True
    return words[:1] in (["module"], ["mod"]) and words[1:2] in (["add"], ["rm"])


def _is_othala(argv: Sequence[str]) -> bool:
    rust = os.environ.get("OTHALA_RUST_BIN")
    names = [os.fspath(a) for a in argv if isinstance(a, str | os.PathLike)]
    if not names:
        return False
    return (rust is not None and names[0] == rust) or (
        "-m" in names
        and "othala" in names[names.index("-m") + 1 : names.index("-m") + 2]
    )


_popen_init = subprocess.Popen.__init__


def _guarded_init(self, args, *rest, **kwargs):  # type: ignore[no-untyped-def]
    argv = [args] if isinstance(args, str | bytes | os.PathLike) else list(args)
    argv = [a.decode() if isinstance(a, bytes) else os.fspath(a) for a in argv]
    if _is_othala(argv):
        check_env(argv, kwargs.get("env") or os.environ)
    _popen_init(self, args, *rest, **kwargs)


def install() -> None:
    from othala import paths

    if getattr(paths.Paths, "_guarded", False):
        return
    from_env = paths.Paths.from_env.__func__  # type: ignore[attr-defined]

    def guarded(cls, env=os.environ):  # type: ignore[no-untyped-def]
        resolved = from_env(cls, env)
        check_paths(resolved)
        return resolved

    setattr(paths.Paths, "from_env", classmethod(guarded))  # noqa: B010
    setattr(paths.Paths, "_guarded", True)  # noqa: B010
    subprocess.Popen.__init__ = _guarded_init  # type: ignore[method-assign]


install()
