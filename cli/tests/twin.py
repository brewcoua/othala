"""Twin sandboxes: the Python CLI runs a command on a machine, and the Rust CLI's recorded run of it is the other side.

Each `Side` is a temporary machine: a HOME and the XDG directories, a checkout,
and a `PATH` holding only the stubs of tests/stubs.py (so no real sudo, package
manager or network is reachable). Both sides started from the same bytes, git
commits included, so a commit id in one side's output is the other's too.

`Twin.same(*args)` runs one command and asserts that what it did equals the
recording (tests/golden, see golden.py): exit code, stdout, stderr, the stubbed tools' call log, the file tree and
the journals, with the sandbox path, transaction ids and clock times scrubbed.
"""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import _guard  # noqa: F401  (fails fast on a real HOME or real tools)
import gitfx
import golden
import inproc
import stubs

CLI = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures/config"
PYTHON = [sys.executable, "-m", "othala"]

_CHECKOUTS: dict[str, Path] = {}

# A git that only reaches local paths: the sandbox's only remote is a directory.
REAL_GIT = """
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_ALLOW_PROTOCOL=file
exec /usr/bin/git "$@"
"""
_FIXED = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.test",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.test",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_ALLOW_PROTOCOL": "file",
}
_TXN = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
_STAMP = re.compile(r"\d{8}-\d{6}")
_TIME = re.compile(r"\b\d\d:\d\d:\d\d\b")
_ISO = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z")


def git(cwd: Path, *args: str) -> str:
    """The real git, for building fixtures only: never inside a sandbox's PATH."""
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **_FIXED},
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def commit(repo: Path, message: str, files: dict[str, str | None]) -> str:
    """Write (or with None, delete) `files` and commit them; the id is the same on every side."""
    for name, body in files.items():
        path = repo / name
        if body is None:
            git(repo, "rm", "-q", "--", name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        git(repo, "add", "--", name)
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@dataclass
class Result:
    code: int
    out: str
    err: str


class Side:
    """One machine, driven by one implementation."""

    def __init__(
        self,
        test: unittest.TestCase,
        name: str,
        launcher: list[str],
        *,
        os_id: str = "arch",
        real_git: bool = False,
        checkout: bool = False,
    ):
        self.name = name
        self.launcher = launcher
        # A test that needs the CLI as it is found by its own interpreter and PYTHONPATH sets this false.
        self.in_process = True
        # Where the CLI under test says it runs from, when that must not be the developer checkout.
        self.source: Path | None = None
        self.base = (
            Path(test.enterContext(tempfile.TemporaryDirectory())).resolve() / name
        )
        self.base.mkdir()
        self.home = self.base / "home"
        self.state = self.home / ".local/state/othala"
        self.config = self.home / ".config/othala"
        self.data = self.home / ".local/share/othala"
        self.repo = self.base / "repo"
        self.origin = self.base / "origin.git"
        (self.home / ".config").mkdir(parents=True)
        run = self.base / "run"
        run.mkdir()
        self.stubs = stubs.install(self.base / "stubs")
        if real_git:
            self.stubs.replace("git", REAL_GIT)
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_RUNTIME_DIR": str(run),
            "TMPDIR": str(run),
            "OTHALA_ROOT": str(self.repo),
            "OTHALA_OS_ID": os_id,
            "PATH": str(self.stubs.bin),
            "NO_COLOR": "1",
            "LC_ALL": "C",
            "CI": "1",
            "PYTHONPATH": str(CLI),
        }
        if checkout:
            self.make_checkout()

    # -- building the machine ---------------------------------------------

    def make_checkout(self, files: dict[str, str] | None = None) -> None:
        """OTHALA_ROOT as a clone of a local `origin.git`, tracking its master.

        The repositories for one set of `files` are built once per process; a side
        starts from a copy of them.
        """
        key = json.dumps(files or {}, sort_keys=True)
        if key not in _CHECKOUTS:
            _CHECKOUTS[key] = self._build_checkout(files)
        built = _CHECKOUTS[key]
        gitfx.copy(built / "work", self.base / "work")
        gitfx.copy(built / "origin.git", self.origin)
        # `repo` was cloned from the built `origin.git`; the copy of it is the remote now.
        gitfx.copy(
            built / "repo", self.repo, also=((built / "origin.git", self.origin),)
        )

    def _build_checkout(self, files: dict[str, str] | None) -> Path:
        base = gitfx.template()
        work = base / "work"
        work.mkdir()
        git(work, "init", "-q", "-b", "master")
        for path in sorted(FIXTURE.rglob("*")):
            if path.is_file():
                (work / path.relative_to(FIXTURE)).parent.mkdir(
                    parents=True, exist_ok=True
                )
                (work / path.relative_to(FIXTURE)).write_bytes(path.read_bytes())
        for name, body in (files or {}).items():
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_text(body)
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "first")
        git(base, "clone", "-q", "--bare", str(work), str(base / "origin.git"))
        git(base, "clone", "-q", str(base / "origin.git"), str(base / "repo"))
        return base

    def upstream_commit(self, message: str, files: dict[str, str | None]) -> str:
        """A commit on origin's master that the checkout has not fetched."""
        work = self.base / "work"
        git(work, "pull", "-q", str(self.origin), "master")
        done = commit(work, message, files)
        git(work, "push", "-q", str(self.origin), "master")
        return done

    def local_commit(self, message: str, files: dict[str, str | None]) -> str:
        return commit(self.repo, message, files)

    def head(self) -> str:
        return git(self.repo, "rev-parse", "HEAD")

    def write(self, rel: str, body: str, mode: int = 0o644) -> Path:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        path.chmod(mode)
        return path

    # -- running -----------------------------------------------------------

    def run(self, *args: str, stdin: str | None = None) -> Result:
        if self.in_process and self.launcher == PYTHON:
            done = inproc.run(
                args, env=self.env, cwd=self.base, input=stdin, source=self.source
            )
            return Result(done.returncode, done.stdout, done.stderr)
        done = subprocess.run(
            [*self.launcher, *args],
            cwd=self.base,
            env=self.env,
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
            check=False,
        )
        return Result(done.returncode, done.stdout, done.stderr)

    # -- what it left behind ----------------------------------------------

    def scrub(self, text: str) -> str:
        text = text.replace(str(self.stubs.bin), "<bin>").replace(
            str(self.base), "<sb>"
        )
        # The recording ran as uid 1000; the CLI asks `getent passwd` about the uid it runs as.
        text = text.replace(f"getent passwd {os.getuid()}", "getent passwd 1000")
        text = _TXN.sub("<txn>", text)
        text = _ISO.sub("<iso>", text)
        return _STAMP.sub("<stamp>", _TIME.sub("<time>", text))

    def calls(self) -> list[str]:
        return [self.scrub(line) for line in self.stubs.calls()]

    def tree(self) -> dict[str, tuple[int, str | None]]:
        found: dict[str, tuple[int, str | None]] = {}
        skip = {self.state / "othala.lock"}
        for path in sorted(self.base.rglob("*")):
            if (
                path in skip
                or path.is_relative_to(self.base / "stubs")
                or path.is_relative_to(self.state / "txn")
                or path.is_relative_to(self.base / "work")
                or path.is_relative_to(self.origin)
                or ".git" in path.relative_to(self.base).parts
            ):
                continue
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                content: str | None = "-> " + self.scrub(os.readlink(path))
            elif stat.S_ISDIR(mode):
                content = None
            else:
                content = self.scrub(path.read_text(errors="replace"))
            found[self.scrub(str(path.relative_to(self.base)))] = (
                stat.S_IMODE(mode),
                content,
            )
        return found

    def journals(self) -> list[dict]:
        """Every journal, in the order they ran, as the two implementations must agree on them."""
        found = []
        for file in (self.state / "txn").glob("*/journal.json"):
            journal = json.loads(file.read_text())
            found.append(journal)
        found.sort(key=lambda j: j["started"])
        return [
            {
                "scope": j["scope"],
                "status": j["status"],
                "command": self.scrub(j["command"]),
                "entries": [
                    (
                        json.loads(
                            self.scrub(
                                json.dumps(
                                    {k: v for k, v in e["op"].items() if k != "sha256"}
                                )
                            )
                        ),
                        self.scrub(e["what"]),
                        e["status"],
                        json.loads(self.scrub(json.dumps(e.get("undo")))),
                        e.get("note"),
                        self.scrub(e["error"]) if "error" in e else None,
                    )
                    for e in j["entries"]
                ],
            }
            for j in found
        ]

    def journal_ids(self) -> list[str]:
        return sorted(
            p.parent.name for p in (self.state / "txn").glob("*/journal.json")
        )


class Twin(unittest.TestCase):
    """A Python side and the golden side, built the same way by `build`."""

    os_id = "arch"
    real_git = False
    checkout = False

    def setUp(self):
        self.recorded = golden.Replay(self, Result)
        self.python = Side(
            self,
            "python",
            PYTHON,
            os_id=self.os_id,
            real_git=self.real_git,
            checkout=self.checkout,
        )
        self.sides = (self.python,)

    def both(self, action: Callable[[Side], None]) -> None:
        for side in self.sides:
            action(side)

    def same(
        self, *args: str, code: int | None = None, stdin: str | None = None
    ) -> Result:
        """Run on both sides; everything observable must be equal to what was recorded."""
        recorded = self.recorded.run(*args, stdin=stdin)
        python = self.python.run(*args, stdin=stdin)
        label = f"{args}\nrust: {recorded}\npython: {python}"
        if code is not None:
            self.assertEqual(recorded.code, code, label)
        self.assertEqual(python.code, recorded.code, label)
        self.assertEqual(self.python.scrub(python.out), recorded.out, label)
        self.assertEqual(self.python.scrub(python.err), recorded.err, label)
        self.assertEqual(self.python.calls(), self.recorded.calls(), label)
        self.assertEqual(self.python.tree(), self.recorded.tree(), label)
        self.assertEqual(self.python.journals(), self.recorded.journals(), label)
        return python
