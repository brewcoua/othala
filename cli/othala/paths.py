"""Resolve the checkout, user directories and desktop session once per invocation."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from os.path import basename, dirname, isabs, isdir, isfile, islink, join, realpath
from stat import S_ISLNK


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


def _has_payloads(checkout: str) -> bool:
    config = join(checkout, "config")
    agents = join(checkout, "agents")
    return (
        not islink(config)
        and not islink(agents)
        and isfile(join(config, "othala.toml"))
        and isdir(agents)
    )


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
    # Set only when root is the managed checkout's payload. None means an
    # explicit OTHALA_ROOT, a developer clone or the legacy config: an updater
    # must not mutate any of those.
    managed_checkout: str | None = None
    _agents: str | None = None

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
        root = env.get("OTHALA_ROOT")
        managed_checkout = None
        agents = None
        if not root:
            root, agents, managed_checkout = _discover(data, home)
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
            managed_checkout=managed_checkout,
            _agents=agents,
        )

    @property
    def agents(self) -> str:
        # The standalone Agents recipe predates XDG data discovery.
        return self._agents or join(self.home, ".local/share/othala/agents")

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


def _discover(data: str, home: str) -> tuple[str, str | None, str | None]:
    config = join(data, "config")
    agents = join(home, ".local/share/othala/agents")
    checkout = join(data, "checkout")

    source_cli = dirname(dirname(realpath(__file__)))
    source = dirname(source_cli)
    # Precedence against an installed legacy config:
    # - a developer clone wins over it, because running the clone's code is
    #   the explicit choice to test the clone's config; the legacy config is
    #   only read around, never changed, and OTHALA_ROOT selects it back;
    # - the managed checkout yields to it unless both legacy paths are absent
    #   or already link to the checkout, so a customized install keeps working
    #   until cutover replaces it with links.
    # Code launched from a staged managed checkout must observe the same
    # legacy-path checks as code launched from outside the checkout.
    if (
        basename(source_cli) == "cli"
        and source != realpath(checkout)
        and _has_payloads(source)
    ):
        return join(source, "config"), join(source, "agents"), None

    git_dir = join(checkout, ".git")
    # The managed checkout owns its Git directory; a worktree or a symlink
    # into a developer clone does not qualify.
    if (
        islink(checkout)
        or islink(git_dir)
        or not isfile(join(git_dir, "HEAD"))
        or not isfile(join(checkout, "cli", "othala", "__main__.py"))
        or not _has_payloads(checkout)
    ):
        return config, None, None

    payloads = []
    for old, name in ((config, "config"), (agents, "agents")):
        payload = join(checkout, name)
        try:
            mode = os.lstat(old).st_mode
        except FileNotFoundError:
            payloads.append(payload)
            continue
        except OSError:
            # An unreadable legacy path is not evidence that it is absent.
            return config, None, None
        if not S_ISLNK(mode) or realpath(old) != realpath(payload):
            return config, None, None
        # Keep the spellings already used by home links.
        payloads.append(old)
    return payloads[0], payloads[1], checkout
