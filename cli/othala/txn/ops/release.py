"""Ops for `release` recipes: download a verified binary or archive, and prune the old version.

Wire formats and semantics are Rust's (`src/txn/ops/release.rs`).
"""

import os
import stat
from collections.abc import Callable, Mapping
from typing import Any

from ...sysio import archive as _archive
from ...sysio import net as _net
from ..fs import Loc, TxnFs
from ..op import Action, TxnError, artifact, missing_dirs, path_undo

TIMEOUT = 1800
CAP = 1 << 30
_TREE_ROOTS = ("home", "data")


def _sibling(dest: Loc, name: str) -> Loc:
    parent = dest.parent()
    return Loc(dest.root, f"{parent.rel}/{name}" if parent and parent.rel else name)


def release_fetch_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    name, version, url = (str(spec[k]) for k in ("name", "version", "url"))
    dest = Loc.parse(spec["dest"])
    # The digest, sha256 unless `algorithm` says sha512 (an Antigravity manifest).
    sha256 = spec.get("sha256")
    algorithm = spec.get("algorithm", "sha256")
    fmt = spec.get("format")
    gunzip = spec.get("gunzip", False)
    needs = spec["needs"]
    if (
        not isinstance(sha256, str | None)
        or algorithm not in ("sha256", "sha512")
        or fmt not in (None, "tar_gz", "tar_xz", "zip")
        or not isinstance(gunzip, bool)
        or not isinstance(needs, list)
        or not all(isinstance(n, str) for n in needs)
    ):
        raise ValueError("invalid release fetch fields")
    shown = fs.show(dest)

    def child(base: Loc, rel: str) -> Loc:
        return Loc(base.root, f"{base.rel}/{rel}")

    def missing_need(base: Loc) -> str | None:
        return next((n for n in needs if fs.lstat(child(base, n)) is None), None)

    def local() -> str:
        digest = fs.sha256(dest, algorithm)
        if digest is None:
            return "missing"
        return "ok" if digest.lower() == str(sha256).lower() else "corrupt"

    def already_done() -> bool:
        missing_dirs(fs, dest)
        meta = fs.lstat(dest)
        if fmt is not None:
            if meta is None:
                return False
            if stat.S_ISDIR(meta.st_mode) and missing_need(dest) is None:
                return True
            raise TxnError(
                f"{shown} exists but is not an unpacked {name} {version}; remove it and run again"
            )
        # The checksum covers the `.gz`, not the file placed from it.
        if sha256 is None or gunzip:
            return meta is not None
        match local():
            case "ok":
                return True
            case "missing":
                return False
        raise TxnError(
            f"{shown} does not match the verified checksum of {name} {version}; remove it and run again"
        )

    def prepare(_id: str, _index: int) -> dict[str, Any]:
        # A binary already in place is not ours to remove on rollback.
        if fs.lstat(dest) is not None:
            return {"undo": "value", "prev": "present"}
        return path_undo(missing_dirs(fs, dest))

    def download(target: Loc, mode: int) -> None:
        _net.fetch(
            fs,
            url,
            target,
            CAP,
            mode,
            sha256=sha256,
            timeout=TIMEOUT,
            algorithm=algorithm,
        )

    def via_cache(finish: Callable[[Loc], None]) -> None:
        temporary = Loc("cache", f"release/download-{os.getpid()}")
        try:
            fs.make_parents(temporary, 0o700)
            download(temporary, 0o600)
            finish(temporary)
        finally:
            _remove_file(fs, temporary)

    def unpack(temporary: Loc) -> None:
        staging = _sibling(dest, f".{name}.part-{os.getpid()}")
        try:
            _archive.unpack(fs, temporary, fmt, staging)  # ty: ignore[invalid-argument-type]
            if (left := missing_need(staging)) is not None:
                raise TxnError(f"the archive has no {left}, which a link points at")
            fs.rename(staging, dest)
        except BaseException:
            _remove_tree(fs, staging)
            raise

    def apply(_: dict[str, Any]) -> str | None:
        fs.make_parents(dest, 0o755)
        try:
            if fmt is not None:
                via_cache(unpack)
            elif gunzip:
                via_cache(lambda temporary: _archive.gunzip(fs, temporary, dest, 0o755))
            else:
                download(dest, 0o755)
        except (OSError, TxnError) as error:
            raise TxnError(
                f"downloading {name} {version} from {url}: {error}"
            ) from error
        return f"{algorithm} {sha256} verified" if sha256 else None

    def verify() -> None:
        if (left := missing_need(dest)) is not None:
            raise TxnError(f"{shown} has no {left}")
        meta = fs.lstat(dest)
        if fmt is not None:
            if meta is None or not stat.S_ISDIR(meta.st_mode):
                raise TxnError(f"{shown} is missing")
        elif sha256 is not None and not gunzip:
            if local() != "ok":
                raise TxnError(f"{shown} does not match its checksum")
        elif meta is None:
            raise TxnError(f"{shown} is missing")

    return Action(
        {
            "op": "release_fetch",
            "name": name,
            "version": version,
            "url": url,
            "dest": dest.wire(),
            "sha256": sha256,
            **({"algorithm": algorithm} if algorithm != "sha256" else {}),
            "format": fmt,
            "gunzip": gunzip,
            "needs": needs,
        },
        lambda: f"download {name} {version} to {shown}",
        already_done,
        prepare,
        apply,
        verify,
    )


def _remove_file(fs: TxnFs, loc: Loc) -> None:
    try:
        fs.unlink(loc)
    except OSError:
        pass


def _remove_tree(fs: TxnFs, loc: Loc) -> None:
    try:
        fs.remove_tree(loc, _TREE_ROOTS, depth=2)
    except OSError:
        pass


def revert_release_fetch(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    dest = Loc.parse(op["dest"])
    made = (
        [Loc.parse(loc) for loc in undo["made"]] if undo.get("undo") == "path" else None
    )

    def revert() -> None:
        if made is None:
            return
        meta = fs.lstat(dest)
        if meta is not None and stat.S_ISDIR(meta.st_mode):
            fs.remove_tree(dest, _TREE_ROOTS, depth=2)
        elif meta is not None:
            fs.unlink(dest)
        fs.remove_made(made)

    return revert


def release_prune_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    old = Loc.parse(spec["old"])
    shown = fs.show(old)

    def apply(undo: dict[str, Any]) -> None:
        trash = Loc.parse(undo["trash"])
        fs.make_parents(trash, 0o700)
        fs.rename(old, trash)

    def verify() -> None:
        if fs.lstat(old) is not None:
            raise TxnError(f"{shown} is still there")

    return Action(
        {"op": "release_prune", "old": old.wire()},
        lambda: f"remove the previous version {shown}",
        lambda: fs.lstat(old) is None,
        lambda txn_id, index: {
            "undo": "trashed",
            "trash": artifact(txn_id, index, "trash").wire(),
        },
        apply,
        verify,
    )


def revert_release_prune(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    old = Loc.parse(op["old"])
    if undo.get("undo") != "trashed":
        raise ValueError("release prune: unexpected undo record")
    trash = Loc.parse(undo["trash"])

    def revert() -> None:
        if fs.lstat(trash) is not None and fs.lstat(old) is None:
            fs.rename(trash, old)

    return revert


BUILDERS = {
    "release_fetch": release_fetch_action,
    "release_prune": release_prune_action,
}
REVERTERS = {
    "release_fetch": revert_release_fetch,
    "release_prune": revert_release_prune,
}
