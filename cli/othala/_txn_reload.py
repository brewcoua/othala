"""Best-effort reload hooks using the Rust journal fields and subprocess argv."""

import logging
import os
import re
import stat
import subprocess
from collections.abc import Mapping
from pathlib import Path

from . import _proc
from . import _theme_files as files
from ._txn_fs import Loc
from .paths import Paths, display_path
from .snapshot import _ALLOWED_ENV, _which

_LOG = logging.getLogger(__name__)
# Description, executable, process to probe, and extra journal fields.
_HOOKS = {
    "tmux": ("reload tmux servers", "tmux", "", ("conf",)),
    "nvim": ("reload Neovim instances", "nvim", "", ()),
    "gsettings": (
        "set the GNOME interface settings",
        "gsettings",
        "",
        ("color_scheme", "icon_theme", "font"),
    ),
    "bat-cache": ("rebuild bat's theme cache", "bat", "", ()),
    "makoctl": ("reload mako", "makoctl", "mako", ()),
    "signal": ("", "pkill", "", ("process", "signal")),
    "kwin-reconfigure": ("reconfigure KWin", "qdbus6", "kwin_wayland", ()),
    "plasma-colorscheme": (
        "apply the Plasma colour scheme",
        "plasma-apply-colorscheme",
        "plasmashell",
        (),
    ),
    "plasma-wallpaper": (
        "set the Plasma wallpaper",
        "plasma-apply-wallpaperimage",
        "plasmashell",
        ("path",),
    ),
}


def _run(program: str, *args: str) -> bool:
    exe = _which(program)
    if exe is None:
        _LOG.debug("%s is not installed (not found on PATH)", program)
        return False
    env = {
        key: value
        for key, value in os.environ.items()
        if key in _ALLOWED_ENV or key.startswith(("LC_", "XDG_", "OTHALA_"))
    }
    _LOG.debug("run: %s", _proc.display([program, *args]))
    try:
        result = subprocess.run(
            [exe, *args],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        _LOG.debug("%s %r failed: %s", program, args, error)
        return False
    if result.returncode:
        _LOG.debug("%s %r failed with status %s", program, args, result.returncode)
    return result.returncode == 0


def _entries(directory: Path) -> list[Path]:
    try:
        return sorted(directory.iterdir(), key=os.fsencode)
    except OSError:
        return []


def _sockets(directory: Path, prefix: str) -> list[str]:
    sockets = []
    for path in _entries(directory):
        if not path.name.startswith(prefix) or display_path(path.name) != path.name:
            continue
        try:
            if path.is_socket():
                sockets.append(str(path))
        except OSError:
            continue
    return sockets


def _next_colorscheme(paths: Paths) -> str:
    try:
        rel = (Path(paths.config_home) / "kdeglobals").relative_to(paths.home)
        loc = Loc.parse({"root": "home", "rel": str(rel)})
    except ValueError as error:
        raise OSError(
            f"{paths.config_home}/kdeglobals is outside {paths.home}"
        ) from error
    try:
        text = ""
        with files._rooted_open(
            paths.home, loc.rel, os.O_RDONLY | os.O_NONBLOCK, "reading"
        ) as fd:
            if fd is not None and stat.S_ISREG(os.fstat(fd).st_mode):
                with open(fd, encoding="utf-8", closefd=False) as config:
                    text = config.read()
    except (OSError, UnicodeError, files.ThemeError) as error:
        _LOG.debug("%s", error)
    general = False
    active = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            general = line == "[General]"
        elif general and line.startswith("ColorScheme="):
            active = line.removeprefix("ColorScheme=").strip()
    return "OthalaAlt" if active == "Othala" else "Othala"


class Reload:
    def __init__(self, paths: Paths, spec: Mapping[str, object]):
        kind = spec.get("hook")
        if not isinstance(kind, str) or kind not in _HOOKS:
            raise ValueError(f"unknown reload hook {kind!r}")
        self.paths = paths
        self.kind = kind
        self.description, self.program, self.process, fields = _HOOKS[kind]
        self.args: dict[str, str] = {}
        if spec.keys() != {"op", "hook", *fields}:
            raise ValueError(f"unexpected fields for {kind} hook")
        for field in fields:
            value = spec[field]
            if not isinstance(value, str) or "\0" in value:
                raise ValueError(f"invalid {field} for {kind} hook")
            value.encode("utf-8")
            self.args[field] = value
        if kind == "signal":
            process = self.args["process"]
            signal = self.args["signal"]
            if not re.fullmatch(r"[\w.][\w.+ -]*", process):
                raise ValueError("expected a process name for signal hook")
            if not re.fullmatch(
                r"(?:[A-Z][A-Z0-9]*|[0-9]+|RT(?:MIN|MAX)[+-][0-9]+)", signal
            ):
                raise ValueError("expected a signal name or number for signal hook")
            # procps -x still accepts a regex; match only the named process.
            self.process = re.sub(r"[.+]", r"\\\g<0>", process)
            self.description = f"send SIG{signal} to {process}"
        elif kind == "tmux" and not os.path.isabs(self.args["conf"]):
            raise ValueError("expected an absolute configuration path for tmux hook")
        elif (
            kind == "plasma-wallpaper"
            and self.args["path"]
            and not os.path.isabs(self.args["path"])
        ):
            raise ValueError("expected an absolute path for plasma-wallpaper hook")

    def wire(self) -> dict[str, str]:
        return {"op": "reload", "hook": self.kind, **self.args}

    def sockets(self) -> list[str]:
        session = self.paths.session
        if self.kind == "tmux":
            return _sockets(Path(session.tmux_tmpdir, f"tmux-{session.uid}"), "")
        out = _sockets(Path(session.runtime_dir), "nvim.")
        for directory in _entries(Path(session.tmpdir, f"nvim.{session.user}")):
            out.extend(p for p in _sockets(directory, "0") if Path(p).name == "0")
        return out

    def already_done(self) -> bool:
        # Like Rust, signal needs a process to talk to; a missing pkill then
        # produces a warning at apply time.
        if self.kind != "signal" and _which(self.program) is None:
            return True
        if self.process and not _run("pgrep", "-x", self.process):
            return True
        if self.kind in ("tmux", "nvim"):
            return not self.sockets()
        return self.kind == "plasma-wallpaper" and not self.args["path"]

    def _each(self, what: str, commands: list[tuple[str, ...]]) -> str:
        ok = sum(_run(self.program, *args) for args in commands)
        if not ok:
            raise OSError(f"no {what} answered")
        return f"{ok} of {len(commands)}"

    def apply(self) -> str | None:
        args = self.args
        match self.kind:
            case "tmux":
                return self._each(
                    "tmux server",
                    [("-S", s, "source-file", args["conf"]) for s in self.sockets()],
                )
            case "nvim":
                return self._each(
                    "Neovim instance",
                    [
                        ("--server", s, "--remote-expr", "execute('OthalaTheme')")
                        for s in self.sockets()
                    ],
                )
            case "gsettings":
                settings = (
                    ("color-scheme", args["color_scheme"]),
                    ("gtk-theme", "Adwaita"),
                    ("icon-theme", args["icon_theme"]),
                    ("font-name", args["font"]),
                )
                self._each(
                    "gsettings key",
                    [
                        ("set", "org.gnome.desktop.interface", key, value)
                        for key, value in settings
                    ],
                )
                return None
            case "bat-cache":
                argv = ("cache", "--build")
                warning = "bat cache --build failed; bat keeps its previous colours"
            case "makoctl":
                argv = ("reload",)
                warning = "makoctl reload failed; the new colours apply at next start"
            case "signal":
                argv = ("-x", f"-{args['signal']}", self.process)
                warning = f"could not signal {args['process']}"
            case "kwin-reconfigure":
                argv = ("org.kde.KWin", "/KWin", "reconfigure")
                warning = (
                    "KWin reconfigure failed; the new settings apply at next login"
                )
            case "plasma-colorscheme":
                argv = (_next_colorscheme(self.paths),)
                warning = (
                    "plasma-apply-colorscheme failed; the colours apply at next login"
                )
            case "plasma-wallpaper":
                argv = (args["path"],)
                warning = "plasma-apply-wallpaperimage failed; the wallpaper applies at next login"
            case _:
                raise AssertionError(f"unhandled reload hook {self.kind!r}")
        if not _run(self.program, *argv):
            raise OSError(warning)
        return None
