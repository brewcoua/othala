"""Search and maintain the wallpaper collection in assets/wallpapers.json."""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..assets import manifest as resolve
from ..assets import store as assets
from ..context import Options, mutating
from ..errors import UsageError
from ..modules import catalog as modules
from ..paths import Paths
from ..sysio import jsondoc as theme
from ..sysio import net as _net
from ..sysio import rooted as _theme_files
from ..txn import engine as txn
from ..txn.fs import Loc, TxnFs
from ..txn.op import TxnError
from ..txn.ops.assets import PACKAGES, image_name, package, package_image
from ..ui.caps import Caps
from ..ui.style import BOLD, dim, paint

_MANIFEST = "assets/wallpapers.json"
_MAX_IMAGE = 128 << 20
# Where Plasma records the desktop and lock screen wallpapers, under $XDG_CONFIG_HOME.
_PLASMA_WALLPAPERS = ("plasma-org.kde.plasma.desktop-appletsrc", "kscreenlockerrc")


@dataclass(frozen=True)
class _Source:
    id: str
    url: str
    attribution: str
    tags: list[str] = field(default_factory=list)


def _wallhaven_id(url: str) -> str | None:
    rest = url.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    host, _, path = rest.partition("/")
    path = re.split(r"[?#]", path, maxsplit=1)[0]
    if host == "wallhaven.cc" and path.startswith("w/"):
        id_ = path[2:].split("/", 1)[0]
    elif host == "whvn.cc":
        id_ = path.split("/", 1)[0]
    elif host == "w.wallhaven.cc":
        leaf = path.rsplit("/", 1)[-1]
        if not leaf.startswith("wallhaven-"):
            return None
        id_ = leaf.removeprefix("wallhaven-").split(".", 1)[0]
    else:
        return None
    return id_ if re.fullmatch(r"[a-z0-9]+", id_) else None


def _wallhaven(id_: str) -> _Source:
    url = f"https://wallhaven.cc/api/v1/w/{id_}"
    try:
        body = _net.get(url, 1 << 20, timeout=30)
    except OSError as error:
        raise TxnError(f"could not ask wallhaven about {id_}: {error}") from error
    context = f"wallhaven's answer for {id_} is not the expected JSON"
    try:
        data = theme._parse_json(body.decode(), context)["data"]
        image = theme._check_string(data["path"])
        tags = data.get("tags", [])
        if not isinstance(tags, list):
            raise TypeError("tags must be a sequence")
        names = [theme._check_string(tag["name"]).lower() for tag in tags]
    except (ValueError, KeyError, TypeError) as error:
        raise TxnError(f"{context}: {error}") from error
    return _Source(f"wallhaven-{id_}", image, f"wallhaven.cc/w/{id_}", names)


def _source(url: str) -> _Source:
    if wallhaven := _wallhaven_id(url):
        return _wallhaven(wallhaven)

    leaf = url.rsplit("/", 1)[-1]
    stem, _, ext = leaf.rpartition(".")
    if "?" in url or "#" in url or ext.lower() not in ("png", "jpg", "jpeg", "webp"):
        raise TxnError(
            f"{url} is not a direct link to an image",
            "give a URL ending in .png, .jpg or .webp, or a wallhaven page",
        )
    found = re.sub(r"[^a-zA-Z0-9_]", "-", stem).lower().strip("-")[:64]
    if not modules.valid_name(found):
        raise TxnError(f"no usable id in {url}", "name it with --id")
    return _Source(found, url, url.removeprefix("https://"))


def _id(id_: str) -> str:
    try:
        return theme._check_name(id_, "wallpaper")
    except ValueError as error:
        raise UsageError(str(error)) from error


def _write(loc: Loc, content: bytes) -> dict[str, object]:
    return {"op": "write_file", "loc": loc.wire(), "content": content, "mode": 0o644}


def _write_manifest(
    paths: Paths,
    command: str,
    manifest: assets.Manifest,
    extra: list[dict[str, object]],
    options: Options,
) -> None:
    def fields(meta: dict[str, Any]) -> dict[str, Any]:
        # Serde writes these in struct order and omits an empty tag list or absent name.
        return {
            "source_url": meta["source_url"],
            "sha256": meta["sha256"],
            "bytes": meta["bytes"],
            "themes": meta.get("themes", []),
            "attribution": meta.get("attribution") or "",
            **({"tags": meta["tags"]} if meta.get("tags") else {}),
            **({"name": meta["name"]} if meta.get("name") is not None else {}),
        }

    document = {id_: fields(manifest[id_]) for id_ in sorted(manifest)}
    content = (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode()
    txn.run(
        paths,
        "wallpaper",
        command,
        [_write(Loc("repo", _MANIFEST), content), *extra],
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )


def add(paths: Paths, url: str, id_: str | None, command: str, options: Options) -> int:
    if id_ is not None:
        _id(id_)
    with mutating(paths, options):
        manifest = resolve.read_manifest(paths)
        source = _source(url)
        id_ = id_ if id_ is not None else _id(source.id)
        if id_ in manifest:
            raise TxnError(
                f"{id_} is already in {_MANIFEST}", "name it otherwise with --id"
            )
        if options.dry_run:
            options.log("info", f"would add {id_} from {source.url}", scope="wallpaper")
            return 0
        options.log("info", f"downloading {source.url}", scope="wallpaper")
        data = _net.get(source.url, _MAX_IMAGE, timeout=120)
        try:
            filename = image_name(id_, data, assets._extension(source.url))
        except TxnError as error:
            raise TxnError(
                f"{source.url} is not an image othala can read: {error}"
            ) from error
        meta = {
            "source_url": source.url,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "themes": [],
            "attribution": source.attribution,
            "tags": source.tags,
        }
        manifest[id_] = meta
        dest = package(id_)
        image = Loc.parse(
            {"root": dest.root, "rel": f"{dest.rel}/contents/images/{filename}"}
        )
        metadata = Loc(dest.root, f"{dest.rel}/metadata.json")
        ops = [
            _write(metadata, assets._metadata(id_, meta).encode()),
            _write(image, data),
        ]
        _write_manifest(paths, command, manifest, ops, options)
        options.log(
            "info",
            f"added {id_} to {_MANIFEST}; commit it to keep it",
            scope="wallpaper",
        )
    return 0


def rm(paths: Paths, ids: Sequence[str], command: str, options: Options) -> int:
    with mutating(paths, options):
        manifest = resolve.read_manifest(paths)
        fs = TxnFs(paths)
        ops: list[dict[str, object]] = []
        for id_ in ids:
            _id(id_)
            if id_ not in manifest:
                raise TxnError(f"no wallpaper {id_} in {_MANIFEST}")
            meta = manifest[id_]
            if themes := meta.get("themes"):
                raise TxnError(f"{id_} is the wallpaper of {', '.join(themes)}")
            if _in_plasma(paths, id_):
                raise TxnError(f"{id_} is the current wallpaper; pick another first")
            dest = package(id_)
            if (image := package_image(fs, dest)) is not None:
                metadata = Loc(dest.root, f"{dest.rel}/metadata.json")
                ops.extend(
                    [
                        {"op": "remove", "loc": metadata.wire(), "prune_up_to": None},
                        {
                            "op": "remove",
                            "loc": image.wire(),
                            "prune_up_to": Loc("home", PACKAGES).wire(),
                        },
                    ]
                )
            del manifest[id_]
        _write_manifest(paths, command, manifest, ops, options)
        if not options.dry_run:
            options.log(
                "info",
                f"removed {len(ids)}; commit {_MANIFEST} to keep it that way",
                scope="wallpaper",
            )
    return 0


def _in_plasma(paths: Paths, id_: str) -> bool:
    """Whether Plasma shows the wallpaper; an unreadable config raises rather than guessing."""
    for name in _PLASMA_WALLPAPERS:
        text = _theme_files.read(paths.config_home, name) or ""
        for line in text.splitlines():
            key, _, value = line.partition("=")
            image = value.strip().removeprefix("file://").rstrip("/")
            if key.strip() == "Image" and (
                image == id_ or f"/wallpapers/{id_}/" in f"{image}/"
            ):
                return True
    return False


def tag(paths: Paths, ids: Sequence[str], command: str, options: Options) -> int:
    manifest = resolve.read_manifest(paths)
    updates = {}
    for id_ in assets._ids(manifest, [_id(id_) for id_ in ids]):
        if not id_.startswith("wallhaven-"):
            if ids:
                options.log(
                    "warn",
                    f"{id_}: not from wallhaven, so there are no tags to fetch",
                    scope="wallpaper",
                )
            continue
        try:
            tags = _wallhaven(id_.removeprefix("wallhaven-")).tags
        except (TxnError, theme.ThemeError) as error:
            options.log("warn", f"{id_}: {error}", scope="wallpaper")
            continue
        options.log(
            "info",
            f"{id_}: {', '.join(tags) if tags else 'no tags'}",
            scope="wallpaper",
        )
        if manifest[id_].get("tags", []) != tags:
            updates[id_] = tags
    if not updates:
        options.log("info", "no tags changed", scope="wallpaper")
        return 0

    with mutating(paths, options):
        # The API calls ran without a lock; keep other edits made while waiting.
        manifest = resolve.read_manifest(paths)
        changed = 0
        for id_, tags in updates.items():
            if (meta := manifest.get(id_)) is not None and meta.get("tags", []) != tags:
                meta["tags"] = tags
                changed += 1
        if not changed:
            options.log("info", "no tags changed", scope="wallpaper")
            return 0
        _write_manifest(paths, command, manifest, [], options)
        if not options.dry_run:
            options.log(
                "info",
                f"{changed} wallpaper(s) retagged; commit {_MANIFEST} to keep it",
                scope="wallpaper",
            )
    return 0


def _match(row: dict, words: Sequence[str]) -> bool:
    text = " ".join([row["id"], *row["tags"]])
    tokens = [token for token in re.split(r"[\W_]+", text.lower()) if token]
    return all(any(token.startswith(word) for token in tokens) for word in words)


def listing(paths: Paths, words: Sequence[str], *, as_json: bool, caps: Caps) -> int:
    manifest = resolve.read_manifest(paths)
    fs = TxnFs(paths)
    queries = [word.lower() for word in words]
    # Only installed wallpapers: nothing listed that Plasma could not show at once.
    rows = [
        {
            "id": id_,
            "path": fs.abs(image),
            "themes": meta.get("themes", []),
            "attribution": meta.get("attribution", ""),
            "tags": meta.get("tags", []),
        }
        for id_, meta in sorted(manifest.items())
        if (image := package_image(fs, package(id_))) is not None
    ]
    matches = [row for row in rows if _match(row, queries)]
    if as_json:
        print(json.dumps(matches, indent=2, ensure_ascii=False))
    elif matches:
        for row in matches:
            name = paint(caps, BOLD, row["id"]) + " " * (20 - len(row["id"]))
            print(f"{name} {dim(caps, ', '.join(row['tags'])) if row['tags'] else ''}")
    elif words:
        raise TxnError(f"no wallpaper matches {' '.join(words)}")
    return 0
