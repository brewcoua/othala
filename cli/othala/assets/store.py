"""Verify, install and prune wallpaper packages, and check font availability."""

import json
import os
import stat
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..commands.txn import Options, _confirm, interactive, mutating
from ..paths import Paths
from ..sysio import jsondoc as theme
from ..sysio import proc as _proc
from ..sysio import rooted as _theme_files
from ..txn import engine as txn
from ..txn.fs import Loc, TxnFs
from ..txn.op import TxnError
from ..txn.ops.assets import corrupt, image_name, local, package, state
from . import manifest as resolve

_LEGACY = Loc("data", "wallpapers")
Manifest = dict[str, Any]


def _ids(manifest: Manifest, named: Sequence[str]) -> Sequence[str]:
    for id_ in named:
        if id_ not in manifest:
            raise TxnError(f"no wallpaper {id_} in assets/wallpapers.json")
    return named or list(manifest)


def _extension(name: str) -> str:
    _, separator, ext = name.rpartition(".")
    return ext if separator else ""


def _metadata(id_: str, meta: Any) -> str:
    name = meta.get("name")
    if name is None:
        tags = meta.get("tags", [])[:2]
        titles = [
            " ".join(word[:1].upper() + word[1:] for word in t.split(" ")) for t in tags
        ]
        name = ", ".join(titles) if tags else id_
    plugin = {"Id": id_, "Name": name}
    if attribution := meta.get("attribution"):
        plugin["Authors"] = [{"Name": attribution}]
    return json.dumps({"KPlugin": plugin}, ensure_ascii=False, indent=2) + "\n"


def fetch_op(id_: str, meta: Any) -> dict[str, object]:
    url = meta["source_url"]
    return {
        "op": "fetch",
        "id": id_,
        "url": url,
        "dest": package(id_).wire(),
        "ext": _extension(url),
        "metadata": _metadata(id_, meta),
        "sha256": meta["sha256"],
        "bytes": meta["bytes"],
    }


def _legacy_file(fs: TxnFs, id_: str) -> Loc | None:
    for name in _theme_files.names(fs.paths.data, _LEGACY.rel):
        if not name.startswith(f"{id_}."):
            continue
        loc = Loc("data", f"{_LEGACY.rel}/{name}")
        meta = _theme_files.metadata(fs.paths.data, loc.rel)
        if meta is not None and stat.S_ISREG(meta.st_mode):
            return loc
    return None


@dataclass
class FetchPlan:
    ops: list[dict[str, object]] = field(default_factory=list)
    present: int = 0
    fetched: int = 0
    moved: int = 0


def plan_fetch(fs: TxnFs, manifest: Manifest, ids: Sequence[str]) -> FetchPlan:
    plan = FetchPlan()
    for id_ in ids:
        meta = manifest[id_]
        dest = package(id_)
        checksum = meta["sha256"]
        found = state(fs, dest, checksum)
        if found == "ok":
            plan.present += 1
            continue
        if found == "corrupt":
            raise TxnError(corrupt(id_))
        old = _legacy_file(fs, id_)
        if old is None or local(fs, old, checksum) != "ok":
            plan.ops.append(fetch_op(id_, meta))
            plan.fetched += 1
            continue

        with _theme_files._rooted_open(
            fs.paths.data, old.rel, os.O_RDONLY | os.O_NONBLOCK, "reading"
        ) as fd:
            if fd is None:
                raise TxnError(f"{id_}: {fs.show(old)} is gone")
            with open(fd, "rb", closefd=False) as image:
                name = image_name(id_, image.read(), _extension(old.rel))
        to = Loc(dest.root, f"{dest.rel}/contents/images/{name}")
        metadata = Loc(dest.root, f"{dest.rel}/metadata.json")
        plan.ops.extend(
            [
                {"op": "move", "from": old.wire(), "to": to.wire()},
                {
                    "op": "write_file",
                    "loc": metadata.wire(),
                    "mode": 0o644,
                    "content": _metadata(id_, meta).encode(),
                },
            ]
        )
        plan.moved += 1
    return plan


def orphans(fs: TxnFs, manifest: Manifest) -> list[Loc]:
    out = []
    for name in _theme_files.names(fs.paths.data, _LEGACY.rel):
        loc = Loc("data", f"{_LEGACY.rel}/{name}")
        meta = fs.lstat(loc)
        id_, dot, _ = name.rpartition(".")
        if (
            meta is not None
            and stat.S_ISREG(meta.st_mode)
            and (id_ if dot else name) not in manifest
        ):
            out.append(loc)
    return out


def _check_fonts(paths: Paths, options: Options) -> bool:
    if not _proc.which("fc-list"):
        options.log(
            "warn",
            "fontconfig is not installed; cannot tell whether the themes' fonts are available",
            scope="assets",
        )
        return True
    rel = "assets/fonts.json"
    shown = TxnFs(paths).show(Loc("repo", rel))
    fonts = theme._read_json(paths.root, rel, required=True)
    if fonts is theme._MISSING:
        raise TxnError(f"{shown} is missing")
    fields = {"source", "package", "used_for"}
    if not isinstance(fonts, dict) or any(
        not isinstance(entry, dict)
        or entry.keys() != fields
        or not all(isinstance(value, str) for value in entry.values())
        for entry in fonts.values()
    ):
        raise TxnError(f"{shown} is not a font manifest")
    complete = True
    for family, entry in fonts.items():
        try:
            found = _proc.run(["fc-list", "-q", family]).code == 0
        except _proc.ProcError:
            found = False
        if not found:
            complete = False
            options.log(
                "warn",
                f"font {family} is missing; install {entry['package']} ({entry['source']})",
                scope="assets",
            )
    if complete:
        options.log(
            "info", "fonts: every family the themes name is installed", scope="assets"
        )
    return complete


def _apply(
    paths: Paths, command: str, ops: list[dict[str, object]], options: Options
) -> None:
    txn.run(
        paths,
        "assets",
        command,
        ops,
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )


def fetch(
    paths: Paths,
    ids: Sequence[str],
    command: str,
    options: Options,
    *,
    check_fonts: bool = True,
) -> int:
    manifest = resolve.read_manifest(paths)
    named = _ids(manifest, ids)
    fs = TxnFs(paths)
    with mutating(paths, options):
        plan = plan_fetch(fs, manifest, named)
        _apply(paths, command, plan.ops, options)
        if not options.dry_run and plan.moved and not fs.listdir(_LEGACY):
            fs.remove_empty_dir(_LEGACY)
        moved, fetched = (
            ("would be moved", "would be fetched")
            if options.dry_run
            else ("moved", "fetched")
        )
        options.log(
            "info",
            f"wallpapers: {plan.present} already installed, {plan.moved} {moved}, {plan.fetched} {fetched}",
            scope="assets",
        )
        if check_fonts:
            _check_fonts(paths, options)
    return 0


def verify(paths: Paths, ids: Sequence[str], options: Options) -> int:
    manifest = resolve.read_manifest(paths)
    fs = TxnFs(paths)
    ok, missing, corrupt_count = 0, 0, 0
    for id_ in _ids(manifest, ids):
        match state(fs, package(id_), manifest[id_]["sha256"]):
            case "ok":
                ok += 1
            case "missing":
                options.log(
                    "warn",
                    f"{id_}: not installed; run othala assets fetch",
                    scope="assets",
                )
                missing += 1
            case "corrupt":
                options.log(
                    "error",
                    f"{id_}: does not match its recorded checksum",
                    scope="assets",
                )
                corrupt_count += 1
    options.log(
        "info",
        f"wallpapers: {ok} verified, {missing} missing, {corrupt_count} corrupt",
        scope="assets",
    )
    return int(not _check_fonts(paths, options) or missing + corrupt_count > 0)


def prune(paths: Paths, command: str, options: Options) -> int:
    fs = TxnFs(paths)
    with mutating(paths, options):
        doomed = orphans(fs, resolve.read_manifest(paths))
        count = len(doomed)
        if not count:
            options.log("info", "nothing to prune", scope="assets")
            return 0
        options.log(
            "warn",
            f"{count} file(s) belong to no wallpaper in assets/wallpapers.json:",
            scope="assets",
        )
        for loc in doomed:
            print(f"  {fs.abs(loc)}", file=sys.stderr)
        if not options.dry_run and not options.yes:
            question = f"delete these {count} file(s)"
            if not interactive(options):
                raise TxnError(
                    f"{question} needs confirmation",
                    "pass --yes to confirm without a prompt",
                )
            if not _confirm(question, False):
                raise TxnError("nothing deleted")
        _apply(
            paths,
            command,
            [
                {"op": "remove", "loc": loc.wire(), "prune_up_to": None}
                for loc in doomed
            ],
            options,
        )
        if not options.dry_run:
            options.log("info", f"deleted {count} file(s)", scope="assets")
    return 0
