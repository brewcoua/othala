"""Resolve the checkout, user directories and desktop session once per invocation."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from os.path import isabs, join


class PathError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def display_path(path: str) -> str:
    """Display native paths as UTF-8 without changing their filesystem spelling."""
    return os.fsencode(path).decode("utf-8", errors="replace")


def _absolute_or(value: str, fallback: str) -> str:
    return value if isabs(value) else fallback


def _text(value: str) -> str:
    try:
        return os.fsencode(value).decode("utf-8")
    except UnicodeDecodeError:
        return ""


@dataclass(frozen=True)
class Session:
    runtime_dir: str
    tmux_tmpdir: str
    tmpdir: str
    uid: int
    user: str


@dataclass(frozen=True)
class Paths:
    home: str
    root: str
    config: str
    state: str
    data: str
    cache: str
    bin_dir: str
    config_home: str
    session: Session

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Paths":
        home = env.get("HOME")
        if not home:
            raise PathError("HOME is not set")
        if not isabs(home):
            raise PathError(
                f"HOME is not an absolute path: {display_path(home)}",
                "set HOME to your home directory",
            )

        def xdg(name: str, default: str) -> str:
            return _absolute_or(env.get(name, ""), join(home, default))

        data = join(xdg("XDG_DATA_HOME", ".local/share"), "othala")
        root = env.get("OTHALA_ROOT") or join(data, "config")
        if not isabs(root):
            # Do not normalize components: the path can cross a symlink.
            try:
                root = join(os.getcwd(), root)
            except OSError as error:
                raise PathError(
                    f"reading the current directory: {error.strerror} (os error {error.errno})"
                ) from error

        config_home = xdg("XDG_CONFIG_HOME", ".config")
        uid = os.getuid()
        return cls(
            home=home,
            root=root,
            config=join(config_home, "othala"),
            state=join(xdg("XDG_STATE_HOME", ".local/state"), "othala"),
            data=data,
            cache=join(xdg("XDG_CACHE_HOME", ".cache"), "othala"),
            bin_dir=join(home, ".local/bin"),
            config_home=config_home,
            session=Session(
                runtime_dir=_absolute_or(
                    env.get("XDG_RUNTIME_DIR", ""), f"/run/user/{uid}"
                ),
                tmux_tmpdir=_absolute_or(env.get("TMUX_TMPDIR", ""), "/tmp"),
                tmpdir=_absolute_or(env.get("TMPDIR", ""), "/tmp"),
                uid=uid,
                user=_text(env.get("USER", "")) or _text(env.get("LOGNAME", "")),
            ),
        )

    @property
    def generated(self) -> str:
        return join(self.state, "generated")

    @property
    def backup(self) -> str:
        return join(self.state, "backup")

    @property
    def local_toml(self) -> str:
        return join(self.config, "local.toml")

    def exported(self) -> dict[str, str]:
        return {
            "OTHALA_ROOT": self.root,
            "OTHALA_CONFIG_DIR": self.config,
            "OTHALA_STATE_DIR": self.state,
            "OTHALA_DATA_DIR": self.data,
            "OTHALA_CACHE_DIR": self.cache,
            "OTHALA_GENERATED_DIR": self.generated,
            "OTHALA_BACKUP_DIR": self.backup,
        }
