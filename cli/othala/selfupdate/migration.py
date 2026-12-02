"""Read-only preflight for retiring the standalone Config and Agents checkouts."""

import hashlib
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..paths import PathError, Paths

_IMPORT = "40476ac005feece9b81fb3f72c627a8d756eec9b"
_CONFIG_ORIGIN = b"https://gitlab.com/futharkd/othala/config"
_AGENTS_ORIGIN = b"https://github.com/brewcoua/agents"

# Local state the Paseo app writes into the Agents clone. It is not part of the
# repo; the monorepo ignores it, so cutover carries it over instead of losing it.
_PASEO_BRIDGE = Path("plugins/paseo-managed-bridge")

_Tree = dict[Path, tuple[bytes, bytes]]


class MigrationError(PathError):
    """The staged checkout or a legacy path could not be verified."""


@dataclass(frozen=True)
class CarryOver:
    """Copy or move `source` to the absent `destination` before archiving."""

    source: Path
    destination: Path


@dataclass(frozen=True)
class MigrationStep:
    action: Literal["archive-and-link", "keep-alias", "keep-legacy", "leave-missing"]
    path: Path
    target: Path
    archive: Path | None = None
    legacy_head: str | None = None
    carry_over: CarryOver | None = None
    # Why a `keep-legacy` path was not touched.
    reason: str | None = None


@dataclass(frozen=True)
class MigrationPlan:
    checkout: Path
    checkout_head: str
    steps: tuple[MigrationStep, MigrationStep]


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="",
    )
    result = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "core.fsmonitor=false",
            "-c",
            f"core.hooksPath={os.devnull}",
            *args,
        ],
        env=env,
        input=stdin,
        stdin=None if stdin is not None else subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip() or str(
            result.returncode
        )
        raise MigrationError(f"{repo}: git {args[0]} failed: {detail}")
    return result.stdout


def _mode(path: Path) -> int | None:
    try:
        return path.lstat().st_mode
    except FileNotFoundError:
        return None


def _checkout(repo: Path) -> str:
    git_dir = repo / ".git"
    if not stat.S_ISDIR(_mode(repo) or 0) or not stat.S_ISDIR(_mode(git_dir) or 0):
        raise MigrationError(f"{repo} is not a standalone Git checkout")
    if _mode(git_dir / "info/grafts") is not None:
        raise MigrationError(f"{repo}: cannot verify grafted Git history")
    for option, path in [
        ("--show-toplevel", repo),
        ("--absolute-git-dir", git_dir),
        ("--git-common-dir", git_dir),
    ]:
        actual = _git(repo, "rev-parse", "--path-format=absolute", option)
        if actual != os.fsencode(path.resolve(strict=True)) + b"\n":
            raise MigrationError(f"{repo} does not own its Git checkout")
    return _git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")


def _tree(repo: Path, ref: str) -> _Tree:
    entries = {}
    for entry in _git(repo, "ls-tree", "-rtz", ref).split(b"\0")[:-1]:
        info, name = entry.split(b"\t", 1)
        mode, _, oid = info.split()
        entries[Path(os.fsdecode(name))] = mode, oid
    return entries


def _local_state(path: Path) -> dict[Path, tuple[int, bytes]] | None:
    """Exec bit and SHA-256 of every file under a plain directory; None if absent."""
    if _mode(path) is None:
        return None
    if not stat.S_ISDIR(_mode(path) or 0):
        raise MigrationError(f"{path}: expected a plain directory")
    state = {}
    pending = [path]
    while pending:
        for entry in pending.pop().iterdir():
            current = entry.lstat()
            rel = entry.relative_to(path)
            if stat.S_ISDIR(current.st_mode):
                pending.append(entry)
            elif stat.S_ISREG(current.st_mode):
                with entry.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").digest()
                state[rel] = current.st_mode & stat.S_IXUSR, digest
            else:
                raise MigrationError(f"{entry}: unsupported local-state entry")
    return state


def _verify_files(
    root: Path,
    tree: _Tree,
    *,
    sha1: bool = False,
    legacy: bool = False,
    local: Path | None = None,
) -> _Tree:
    """Check exact bytes and Git modes on disk; return SHA-256 content IDs.

    `sha1` is the object format of the repo `tree` came from. The returned IDs
    do not depend on it, so clones of either format compare with `_imported`.
    """
    if not tree or not stat.S_ISDIR(_mode(root) or 0):
        raise MigrationError(f"{root} is not a populated payload directory")
    seen = set()
    files = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            rel = path.relative_to(root)
            if legacy and rel == Path(".git"):
                continue
            if rel not in tree:
                if rel == local:
                    continue
                raise MigrationError(f"{path}: untracked or ignored entry")
            seen.add(rel)
            mode, oid = tree[rel]
            current = path.lstat()
            if mode == b"040000" and stat.S_ISDIR(current.st_mode):
                files[rel] = mode, b""
                pending.append(path)
                continue
            if mode == b"120000" and stat.S_ISLNK(current.st_mode):
                data = os.fsencode(os.readlink(path))
                header = f"blob {len(data)}\0".encode()
                digest = hashlib.sha256(header + data)
                old_digest = (
                    hashlib.sha1(header + data, usedforsecurity=False)
                    if sha1
                    else digest
                )
            elif stat.S_ISREG(current.st_mode) and mode == (
                b"100755" if current.st_mode & stat.S_IXUSR else b"100644"
            ):
                header = f"blob {current.st_size}\0".encode()
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(
                        stream, lambda header=header: hashlib.sha256(header)
                    )
                    old_digest = digest
                    if sha1:
                        stream.seek(0)
                        old_digest = hashlib.file_digest(
                            stream,
                            lambda header=header: hashlib.sha1(
                                header, usedforsecurity=False
                            ),
                        )
            else:
                raise MigrationError(f"{path}: tracked mode differs or is unsupported")
            if old_digest.hexdigest().encode() != oid:
                raise MigrationError(f"{path}: tracked content differs from HEAD")
            files[rel] = mode, digest.hexdigest().encode()
    if missing := tree.keys() - seen:
        raise MigrationError(f"{root / min(missing)}: tracked entry is missing")
    return files


def _verify_index(repo: Path, head: str, *payloads: str) -> None:
    if _git(
        repo,
        "diff-index",
        "--cached",
        "--ignore-submodules=none",
        "--name-only",
        head,
        "--",
        *payloads,
    ):
        raise MigrationError(f"{repo}: staged changes")


def _verify_legacy(repo: Path, head: str, origin: bytes) -> None:
    git_dir = repo / ".git"
    for name in (
        "MERGE_HEAD",
        "CHERRY_PICK_HEAD",
        "REVERT_HEAD",
        "rebase-apply",
        "rebase-merge",
        "BISECT_START",
        "objects/info/alternates",
        "worktrees",
    ):
        if _mode(git_dir / name) is not None:
            raise MigrationError(f"{repo}: unsupported Git state ({name})")
    _verify_index(repo, head)
    urls = _git(repo, "remote", "get-url", "--all", "origin")
    if urls not in (origin + b"\n", origin + b".git\n"):
        raise MigrationError(
            f"{repo}: origin is not the standalone project's HTTPS URL"
        )
    default = _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD").strip()
    branch = os.fsdecode(_git(repo, "symbolic-ref", "HEAD").removesuffix(b"\n"))
    upstream = _git(
        repo, "for-each-ref", "--format=%(upstream:remotename) %(upstream)", branch
    ).strip()
    if (
        not default.startswith(b"refs/remotes/origin/")
        or upstream != b"origin " + default
        or _git(repo, "rev-parse", "--verify", os.fsdecode(default)).strip()
        != head.encode()
    ):
        raise MigrationError(
            f"{repo}: HEAD is not at the recorded origin default branch"
        )
    if _git(repo, "rev-list", "--max-count=1", "--all", "--not", "--remotes=origin"):
        raise MigrationError(f"{repo}: unpublished local refs")


def _step(
    repo: Path,
    target: Path,
    origin: bytes,
    imported: _Tree,
    *,
    local: Path | None = None,
) -> MigrationStep:
    mode = _mode(repo)
    if mode is None:
        # A missing leaf beneath a dangling parent is not a usable legacy path.
        for parent in repo.parents:
            if _mode(parent) is not None:
                if not parent.is_dir():
                    raise MigrationError(f"{parent} is not a directory")
                break
        return MigrationStep("leave-missing", repo, target)
    if stat.S_ISLNK(mode):
        if repo.is_dir() and repo.resolve(strict=True) == target.resolve(strict=True):
            return MigrationStep("keep-alias", repo, target)
        raise MigrationError(f"{repo} does not point to {target}")
    if not stat.S_ISDIR(mode):
        raise MigrationError(f"{repo} is not a checkout directory")

    head = _checkout(repo)
    _verify_legacy(repo, head, origin)
    sha1 = _git(repo, "rev-parse", "--show-object-format").strip() == b"sha1"
    files = _verify_files(repo, _tree(repo, head), sha1=sha1, legacy=True, local=local)
    if files != imported:
        raise MigrationError(f"{repo}: tracked tree differs from the import")
    carry_over = None
    if local is not None and (state := _local_state(repo / local)) is not None:
        destination = target / local
        if not stat.S_ISDIR(_mode(destination.parent) or 0):
            raise MigrationError(f"{destination.parent}: carry-over parent is missing")
        if (existing := _local_state(destination)) is None:
            carry_over = CarryOver(repo / local, destination)
        elif existing != state:
            raise MigrationError(f"{destination}: exists with different content")

    archive = repo.with_name(f"{repo.name}.pre-monorepo")
    suffix = 0
    while _mode(archive) is not None:
        suffix += 1
        archive = repo.with_name(f"{repo.name}.pre-monorepo.{suffix}")
    return MigrationStep("archive-and-link", repo, target, archive, head, carry_over)


def _imported(checkout: Path, anchor: str, name: str) -> _Tree:
    """The import's payload as `_verify_files` reports a directory.

    Legacy clones may use another object format than the checkout, so they
    compare by modes and content, not by object or commit IDs.
    """
    tree = _tree(checkout, f"{anchor}:{name}")
    blobs = [oid for mode, oid in tree.values() if mode != b"040000"]
    out = _git(
        checkout, "cat-file", "--batch", stdin=b"".join(o + b"\n" for o in blobs)
    )
    digests = {}
    pos = 0
    for oid in blobs:
        end = out.index(b"\n", pos)
        size = int(out[pos:end].split()[2])
        data = out[end + 1 : end + 1 + size]
        digests[oid] = hashlib.sha256(b"blob %d\0" % size + data).hexdigest().encode()
        pos = end + size + 2
    return {
        rel: (mode, b"" if mode == b"040000" else digests[oid])
        for rel, (mode, oid) in tree.items()
    }


def _staged_payload(
    checkout: Path, head: str, name: str, *, local: Path | None = None
) -> _Tree:
    """Check the staged payload on disk against HEAD.

    HEAD descends from the import anchor, so the payload may have moved on; only
    the legacy clones are compared with what was imported.
    """
    return _verify_files(
        checkout / name, _tree(checkout, f"{head}:{name}"), sha1=True, local=local
    )


def plan_migration(
    paths: Paths, *, import_commit: str = _IMPORT, keep_customized: bool = False
) -> MigrationPlan:
    """Plan against the installer staging path, even while legacy discovery wins.

    The default import anchor is pinned. Any explicit anchor must be trusted by
    the caller. This is a snapshot; a cutover must revalidate it under its
    mutation lock and use a no-overwrite rename for each archive.

    A legacy path that cannot be proven identical to the import raises, unless
    `keep_customized` turns it into a `keep-legacy` step that is left alone.
    """

    def step(*args: Any, **kwargs: Any) -> MigrationStep:
        try:
            return _step(*args, **kwargs)
        except MigrationError as error:
            if not keep_customized:
                raise
            return MigrationStep("keep-legacy", args[0], args[1], reason=str(error))

    data = Path(paths.data)
    checkout = data / "checkout"
    try:
        head = _checkout(checkout)
        if _git(checkout, "rev-parse", "--show-object-format").strip() != b"sha1":
            raise MigrationError(f"{checkout}: expected the SHA-1 monorepo")
        anchor = (
            _git(
                checkout,
                "rev-parse",
                "--verify",
                "--end-of-options",
                f"{import_commit}^{{commit}}",
            )
            .strip()
            .decode("ascii")
        )
        _git(checkout, "merge-base", "--is-ancestor", anchor, head)
        entry = checkout / "cli/othala/__main__.py"
        if (
            not stat.S_ISREG(_mode(entry) or 0)
            or not stat.S_ISDIR(_mode(entry.parent) or 0)
            or not stat.S_ISDIR(_mode(entry.parent.parent) or 0)
            or not _git(
                checkout, "ls-tree", head, "--", str(entry.relative_to(checkout))
            ).startswith(b"100")
        ):
            raise MigrationError(f"{entry}: staged CLI entry point is missing")

        _verify_index(checkout, head, "config", "agents")
        config_files = _staged_payload(checkout, head, "config")
        manifest = config_files.get(Path("othala.toml"))
        if manifest is None or manifest[0] not in (b"100644", b"100755"):
            raise MigrationError(
                f"{checkout / 'config'}: expected a tracked othala.toml"
            )
        _staged_payload(checkout, head, "agents", local=_PASEO_BRIDGE)
        agents = Path(paths.home) / ".local/share/othala/agents"
        return MigrationPlan(
            checkout,
            head,
            (
                step(
                    data / "config",
                    checkout / "config",
                    _CONFIG_ORIGIN,
                    _imported(checkout, anchor, "config"),
                ),
                step(
                    agents,
                    checkout / "agents",
                    _AGENTS_ORIGIN,
                    _imported(checkout, anchor, "agents"),
                    local=_PASEO_BRIDGE,
                ),
            ),
        )
    except OSError as error:
        raise MigrationError(str(error)) from error
