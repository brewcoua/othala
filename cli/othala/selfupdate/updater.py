"""Update the managed checkout (cli, config and agents) by fast-forwarding it.

Replaces the Rust binary self-update with the repo-pull semantics of
`src/repo.rs`: fetch the configured upstream, refuse a tracked-dirty tree
before fetching, do nothing when equal or ahead, refuse divergence, move only
by fast-forward. Every git call runs with hooks off, so a hook the checkout
(or the update) carries never runs as a side effect.

The txn API has no git operation yet, so the move is done here with Rust's
rollback: `git reset --keep` back to the old commit. Links left dangling by
payload files the update deletes go through `txn.run`; if that fails, the
move is reverted too.

The app, the payload and the venv move together. When the lock or the project
file changed, the new commit's locked runtime venv is built beside the live one
(`cli/.venv.new`) and must run the new code before anything is committed to;
the live venv is only swapped for it after the links are done, so a failure
anywhere leaves the old commit with its untouched venv. After the swap the
command re-executes the new venv's Python (`reexec`) rather than keep running
on a sys.path that now names other packages.
"""

import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from os.path import isfile, join
from pathlib import Path
from typing import NoReturn

from .. import __version__ as VERSION
from .. import compat
from ..link.plan import normalize, resolve
from ..paths import PathError, Paths
from ..sysio import proc as _proc
from ..txn import engine as txn
from ..txn.ops.checkout import GIT

_LOG = logging.getLogger(__name__)
_STABLE_TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
_SCHEMA = re.compile(rb"^CONFIG_SCHEMA\s*=\s*(\d+)\s*$", re.MULTILINE)
_VERSION = re.compile(rb'^__version__\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
_NOT_MANAGED = (
    "self update only updates the managed checkout, and this install is not one"
)


class SelfUpdateError(PathError):
    """A refusal or failure, with the hint to show."""


def _short(commit: str) -> str:
    return commit[:12]


@dataclass(frozen=True)
class Available:
    """What `self update --check --json` prints, in this field order."""

    current: str
    latest: str
    tag: str
    newer: bool

    def to_json(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Outcome:
    """`kind` is one of up-to-date, ahead, available (dry run) or updated."""

    kind: str
    from_commit: str
    to_commit: str
    # The live venv was replaced: this process must not import anything more.
    venv_swapped: bool = False


def _version(text: str) -> tuple[int, int, int]:
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", text)
    if match is None:
        raise SelfUpdateError(f"{text} is not a version")
    return int(match[1]), int(match[2]), int(match[3])


def tag_version(version: str) -> str:
    """`X.Y.Z` (or `vX.Y.Z`) as the tag `vX.Y.Z`."""
    text = version.removeprefix("v")
    if _STABLE_TAG.fullmatch(f"v{text}") is None:
        raise SelfUpdateError(f"{version} is not a version", "use X.Y.Z")
    return f"v{text}"


class Updater:
    """Git operations on the managed checkout.

    `git` and `tool` (uv and the staged venv's Python) are the command seams;
    tests wrap them to record calls.
    """

    def __init__(
        self,
        paths: Paths,
        *,
        git: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        tool: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ):
        if paths.managed_checkout is None:
            raise SelfUpdateError(
                _NOT_MANAGED,
                "update it with git, or install the managed checkout with install.sh",
            )
        self.paths = paths
        self.dir: str = paths.managed_checkout
        self._git = git or self._run
        self._tool = tool or self._run_tool

    # --- git -----------------------------------------------------------

    @staticmethod
    def _run(
        argv: list[str], *, interactive: bool = False
    ) -> subprocess.CompletedProcess[str]:
        # Fetch may ask for an SSH passphrase, so it keeps the terminal.
        _LOG.debug("run: %s", _proc.display([*GIT, *argv]))
        return subprocess.run(
            [*GIT, *argv],
            stdin=None if interactive else subprocess.DEVNULL,
            stdout=None if interactive else subprocess.PIPE,
            stderr=None if interactive else subprocess.PIPE,
            text=True,
            errors="replace",
            check=False,
        )

    @staticmethod
    def _run_tool(
        argv: list[str], *, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        _LOG.debug("run: %s", _proc.display(argv))
        return subprocess.run(
            argv,
            cwd="/",
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )

    def git(
        self, *argv: str, interactive: bool = False
    ) -> subprocess.CompletedProcess[str]:
        args = ["-C", self.dir, *argv]
        if interactive:
            return self._git(args, interactive=True)
        return self._git(args)

    def out(self, *argv: str) -> str:
        done = self.git(*argv)
        if done.returncode:
            raise SelfUpdateError(
                f"git {argv[0]} failed: {(done.stderr or '').strip() or done.returncode}"
            )
        return (done.stdout or "").rstrip("\r\n")

    def rev(self, what: str) -> str | None:
        done = self.git("rev-parse", "--verify", "--quiet", f"{what}^{{commit}}")
        return (done.stdout or "").strip() if done.returncode == 0 else None

    def head(self) -> str:
        head = self.rev("HEAD")
        if head is None:
            raise SelfUpdateError("the managed checkout has no commit")
        return head

    def is_ancestor(self, ancestor: str, of: str) -> bool:
        return self.git("merge-base", "--is-ancestor", ancestor, of).returncode == 0

    def dirty(self) -> list[str]:
        # Untracked files do not stop a fast-forward and are not counted.
        out = self.out("status", "--porcelain", "--untracked-files=no")
        return [line for line in out.splitlines() if line.strip()]

    def upstream(self) -> str:
        found = self.rev("@{upstream}")
        if found is None:
            raise SelfUpdateError(
                "the managed checkout's branch tracks no upstream",
                f"set one with git -C {self.dir} branch --set-upstream-to origin/master",
            )
        return found

    def remote(self) -> str:
        branch = self.git("symbolic-ref", "--quiet", "--short", "HEAD")
        name = ""
        if branch.returncode == 0:
            key = f"branch.{(branch.stdout or '').strip()}.remote"
            name = (self.git("config", key).stdout or "").strip()
        if not name:
            raise SelfUpdateError(
                "the managed checkout's branch tracks no upstream",
                f"set one with git -C {self.dir} branch --set-upstream-to origin/master",
            )
        return name

    # --- check ---------------------------------------------------------

    def tags(self) -> list[str]:
        """Stable release tags of the upstream, without touching the checkout."""
        out = self.out("ls-remote", "--tags", "--refs", self.remote())
        found = []
        for line in out.splitlines():
            ref = line.partition("\t")[2].removeprefix("refs/tags/")
            if _STABLE_TAG.fullmatch(ref):
                found.append(ref)
        return found

    def check(self, pinned: str | None = None) -> Available:
        """`self update --check --json`: the newest upstream tag, or `pinned`."""
        if pinned is not None:
            tag = tag_version(pinned)
        else:
            tags = self.tags()
            if not tags:
                raise SelfUpdateError(
                    "finding the latest othala release: the upstream has no release tag"
                )
            tag = max(tags, key=lambda t: _version(t[1:]))
        latest = tag[1:]
        return Available(
            current=VERSION,
            latest=latest,
            tag=tag,
            newer=_version(latest) > _version(VERSION),
        )

    # --- update --------------------------------------------------------

    def require_signed(self) -> bool:
        try:
            text = Path(self.paths.local_toml).read_text("utf-8")
        except FileNotFoundError:
            return False
        try:
            document = tomllib.loads(text.removeprefix("﻿"))
        except tomllib.TOMLDecodeError as error:
            raise SelfUpdateError(
                f"reading {self.paths.local_toml}: {error}"
            ) from error
        update = document.get("update")
        return isinstance(update, dict) and update.get("require_signed") is True

    def verify_signature(self, commit: str) -> None:
        done = self.git("verify-commit", commit)
        if done.returncode:
            line = (done.stderr or "").strip().splitlines()
            raise SelfUpdateError(
                f"{_short(commit)} is not signed by a key you trust: "
                f"{line[-1] if line else ''}",
                "import the signing key, or drop [update] require_signed from local.toml",
            )

    def plan(
        self, *, fetch: bool, pin: str | None = None, tags: bool = False
    ) -> tuple[str, str] | str:
        """`(from, to)` to move, or `up-to-date` / `ahead`."""
        if not isfile(join(self.dir, ".git", "HEAD")):
            raise SelfUpdateError(f"{self.dir} is not a git checkout")
        dirty = self.dirty()
        if dirty:
            raise SelfUpdateError(
                f"the managed checkout has {len(dirty)} uncommitted change(s)",
                f"commit or stash them (git -C {self.dir} status), then update again",
            )
        if fetch:
            # --tags: a pin names a tag the default fetch may not bring.
            extra = ("--tags", self.remote()) if tags else ()
            done = self.git("fetch", "--quiet", *extra, interactive=True)
            if done.returncode:
                raise SelfUpdateError(f"git fetch failed ({done.returncode})")
        source, target = self.head(), None
        if pin is not None:
            target = self.rev(f"refs/tags/{pin}")
            if target is None:
                raise SelfUpdateError(
                    f"the upstream has no tag {pin}",
                    "check the version with self update --check",
                )
        else:
            target = self.upstream()
        if source == target:
            return "up-to-date"
        if self.is_ancestor(source, target):
            return source, target
        if pin is not None:
            # Pins may go backwards (Rust installed older releases too), but
            # never across history that is not the checkout's own.
            if self.is_ancestor(target, source):
                return source, target
            raise SelfUpdateError(
                "the managed checkout and the pinned release have diverged",
                f"rebase or merge by hand in {self.dir}",
            )
        if self.is_ancestor(target, source):
            return "ahead"
        raise SelfUpdateError(
            "the managed checkout and its upstream have diverged",
            f"rebase or merge by hand in {self.dir}",
        )

    def _blob(self, commit: str, path: str) -> bytes | None:
        done = subprocess.run(
            [*GIT, "-C", self.dir, "show", f"{commit}:{path}"],
            capture_output=True,
            check=False,
        )
        return done.stdout if done.returncode == 0 else None

    def check_compat(self, commit: str) -> None:
        """Refuse a target whose config/othala.toml its own CLI cannot read."""
        manifest = self._blob(commit, "config/othala.toml")
        if manifest is None:
            return  # predates the manifest
        version = _VERSION.search(self._blob(commit, "cli/othala/__init__.py") or b"")
        schema = _SCHEMA.search(self._blob(commit, "cli/othala/compat.py") or b"")
        if version is None or schema is None:
            raise SelfUpdateError(
                f"{_short(commit)} carries no readable CLI version or config schema",
                "the target is not an othala checkout this updater understands",
            )
        with tempfile.TemporaryDirectory() as root:
            Path(root, "othala.toml").write_bytes(manifest)
            try:
                found = compat.read(replace(self.paths, root=root))
            except compat.CompatError as error:
                raise SelfUpdateError(
                    f"{_short(commit)}: {error}", "not updating to it"
                ) from error
        if found is None:
            return
        target_version = version[1].decode()
        target_schema = int(schema[1])
        matches = found.cli.matches(target_version)
        if not matches or found.schema != target_schema:
            raise SelfUpdateError(
                f"{_short(commit)} needs othala {found.cli} and schema {found.schema}, "
                f"but carries othala {target_version} (schema {target_schema})",
                "not updating to it",
            )

    def deleted_links(self, source: str, target: str) -> list[dict[str, object]]:
        """Removals of home links to module files the move deletes.

        `link` plans only the files that are there, so a removed module would
        leave its links dangling. A link repointed by hand is not ours.
        """
        out = self.out(
            "diff", "-z", "--name-only", "--no-renames", "--diff-filter=D",
            source, target, "--", "config/modules",
        )  # fmt: skip
        ops: list[dict[str, object]] = []
        for path in out.split("\0"):
            parts = path.split("/", 5)
            if (
                len(parts) != 6
                or parts[0] != "config"
                or parts[1] != "modules"
                or parts[4] != "home"
            ):
                continue
            rel = parts[5]
            link = join(self.paths.home, rel)
            try:
                was = os.readlink(link)
            except OSError:
                continue
            inside = path.removeprefix("config/")
            owned = {
                normalize(join(self.paths.root, inside)),
                normalize(join(self.dir, path)),
            }
            if resolve(normalize(link), was) in owned:
                ops.append(
                    {
                        "op": "remove",
                        "loc": {"root": "home", "rel": rel},
                        "prune_up_to": {"root": "home", "rel": ""},
                    }
                )
        return ops

    # --- venv ----------------------------------------------------------

    @property
    def venv(self) -> Path:
        return Path(self.dir, "cli/.venv")

    def venv_changes(self, source: str, target: str) -> bool:
        """Whether the move changes the locked environment of a venv we manage."""
        if not self.venv.is_dir():
            return False
        done = self.git(
            "diff", "--quiet", source, target, "--", "cli/uv.lock", "cli/pyproject.toml"
        )
        return done.returncode != 0

    def stage_venv(self, expected: str) -> Path:
        """Build the locked runtime venv of the checked-out tree and run it once.

        `expected` is the version string the new code must report.
        """
        new = self.venv.with_name(".venv.new")
        shutil.rmtree(new, ignore_errors=True)  # an interrupted update's leftover
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")
        }
        env["UV_PROJECT_ENVIRONMENT"] = str(new)
        project = join(self.dir, "cli")
        python = f"{sys.version_info.major}.{sys.version_info.minor}"
        try:
            done = self._tool(
                ["uv", "sync", "--project", project, "--locked", "--no-dev"]
                + ["--python", python],
                env=env,
            )
            if done.returncode:
                lines = (done.stderr or "").strip().splitlines()
                raise SelfUpdateError(
                    f"building the new environment failed: {lines[-1] if lines else done.returncode}",
                    "the checkout is unchanged; check the network and uv, then update again",
                )
            interpreter = str(new / "bin/python")
            purelib = self._tool(
                [interpreter, "-I", "-B", "-c"]
                + ["import sysconfig; print(sysconfig.get_path('purelib'))"]
            )
            if purelib.returncode or not (purelib.stdout or "").strip():
                raise SelfUpdateError("the new environment has no site-packages")
            Path((purelib.stdout or "").strip(), "othala.pth").write_text(
                f"{project}\n", "utf-8"
            )
            said = self._tool(
                [interpreter, "-E", "-s", "-B", "-m", "othala"] + ["self", "version"]
            )
            if said.returncode or (said.stdout or "").strip() != expected:
                raise SelfUpdateError(
                    f"the new environment runs {(said.stdout or said.stderr or '').strip()!r}, "
                    f"not {expected!r}"
                )
        except (OSError, SelfUpdateError):
            shutil.rmtree(new, ignore_errors=True)
            raise
        return new

    def swap_venv(self, new: Path) -> None:
        """Rename the staged venv into place; the old one goes only afterwards."""
        old = self.venv.with_name(".venv.old")
        shutil.rmtree(old, ignore_errors=True)
        os.rename(self.venv, old)
        try:
            os.rename(new, self.venv)
        except OSError:
            os.rename(old, self.venv)
            raise
        shutil.rmtree(old, ignore_errors=True)

    def update(self, *, pin: str | None = None, dry_run: bool = False) -> Outcome:
        """Fetch and fast-forward the checkout, or to the tag `pin`."""
        tag = tag_version(pin) if pin is not None else None
        planned = self.plan(fetch=not dry_run, pin=tag, tags=True)
        if isinstance(planned, str):
            head = self.head()
            return Outcome(planned, head, head)
        source, target = planned
        if self.require_signed():
            self.verify_signature(target)
        self.check_compat(target)
        if dry_run:
            return Outcome("available", source, target)
        removals = self.deleted_links(source, target)
        resync = self.venv_changes(source, target)
        if resync and shutil.which("uv") is None:
            raise SelfUpdateError(
                "this update changes the locked environment, and uv is not on PATH",
                "install uv (pacman -S uv, dnf install uv), then update again",
            )
        # --ff-only refuses a downgrade pin; `--keep` moves a clean tree
        # either way and refuses rather than lose a change made since.
        move = (
            ("merge", "--ff-only", "--quiet", target)
            if self.is_ancestor(source, target)
            else ("reset", "--keep", "--quiet", target)
        )
        done = self.git(*move)
        if done.returncode or self.head() != target:
            self.revert(source)
            raise SelfUpdateError(
                f"moving the managed checkout to {_short(target)} failed: "
                f"{(done.stderr or '').strip()}"
            )
        staged = None
        try:
            if resync:
                staged = self.stage_venv(f"othala {self._version_at(target)}")
            txn.run(self.paths, "self", "self update", removals)
            if staged is not None:
                self.swap_venv(staged)
        except (txn.TxnError, SelfUpdateError, OSError) as error:
            if staged is not None:
                shutil.rmtree(staged, ignore_errors=True)
            self.revert(source)
            if isinstance(error, SelfUpdateError):
                raise
            hint = error.hint if isinstance(error, txn.TxnError) else None
            raise SelfUpdateError(str(error), hint) from error
        return Outcome("updated", source, target, venv_swapped=staged is not None)

    def reexec(self) -> NoReturn:
        """Replace this process with the swapped venv's `self version`.

        The running interpreter's sys.path still names the venv that was just
        renamed over, so a lazy import here could mix old and new packages.
        Nothing is imported after this; the new process says what it is.
        """
        python = str(self.venv / "bin/python")
        os.execv(python, [python, "-s", "-B", "-m", "othala", "self", "version"])

    def _version_at(self, commit: str) -> str:
        found = _VERSION.search(self._blob(commit, "cli/othala/__init__.py") or b"")
        if found is None:
            raise SelfUpdateError(f"{_short(commit)} carries no readable CLI version")
        return found[1].decode()

    def revert(self, source: str) -> None:
        """Back to `source`; `--keep` refuses rather than lose a newer change."""
        if self.rev("HEAD") != source:
            done = self.git("reset", "--keep", "--quiet", source)
            if done.returncode:
                raise SelfUpdateError(
                    f"could not move the managed checkout back to {_short(source)}: "
                    f"{(done.stderr or '').strip()}"
                )


__all__ = [
    "Available",
    "Outcome",
    "SelfUpdateError",
    "Updater",
    "tag_version",
]
