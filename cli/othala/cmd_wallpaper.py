"""Search and maintain the wallpaper collection in assets/wallpapers.json."""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from . import _net, assets, catalogue, cmd_theme, modules, resolve, theme
from ._theme_files import UsageError
from ._txn_assets import PACKAGES, image_name, package, package_image
from ._txn_fs import Loc, TxnFs
from ._txn_op import TxnError
from .cmd_txn import Options, mutating
from .paths import Paths
from .render import Write

_MANIFEST = "assets/wallpapers.json"
_MAX_IMAGE = 128 << 20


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
    loc = Loc("repo", _MANIFEST)
    ops = cmd_theme._ops([Write(loc, TxnFs(paths).abs(loc), content, 0o644)], [])
    cmd_theme._run_ops(paths, "wallpaper", command, [*ops, *extra], options)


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
        fs = TxnFs(paths)
        image = Loc.parse(
            {"root": dest.root, "rel": f"{dest.rel}/contents/images/{filename}"}
        )
        metadata = Loc(dest.root, f"{dest.rel}/metadata.json")
        ops = cmd_theme._ops(
            [
                Write(
                    metadata,
                    fs.abs(metadata),
                    assets._metadata(id_, meta).encode(),
                    0o644,
                ),
                Write(image, fs.abs(image), data, 0o644),
            ],
            [],
        )
        _write_manifest(paths, command, manifest, ops, options)
        options.log(
            "info",
            f"added {id_} to {_MANIFEST}; commit it to keep it",
            scope="wallpaper",
        )
        cmd_theme._write_index(paths, command, options)
    return 0


def rm(paths: Paths, ids: Sequence[str], command: str, options: Options) -> int:
    with mutating(paths, options):
        manifest = resolve.read_manifest(paths)
        active = resolve.read_state(paths)
        current = active["wallpaper"]["id"] if active is not None else None
        fs = TxnFs(paths)
        ops: list[dict[str, object]] = []
        for id_ in ids:
            _id(id_)
            if id_ not in manifest:
                raise TxnError(f"no wallpaper {id_} in {_MANIFEST}")
            meta = manifest[id_]
            if presets := meta.get("themes"):
                raise TxnError(
                    f"{id_} is the wallpaper of {', '.join(presets)}; point the preset at another first"
                )
            if id_ == current:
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
        cmd_theme._write_index(paths, command, options)
    return 0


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
        cmd_theme._write_index(paths, command, options)
    return 0


def _strings(row: dict, key: str) -> list[str]:
    values = row.get(key)
    return (
        [value for value in values if isinstance(value, str)]
        if isinstance(values, list)
        else []
    )


def _match(row: dict, words: Sequence[str]) -> bool:
    id_ = row.get("id")
    text = " ".join(
        [
            id_ if isinstance(id_, str) else "",
            *_strings(row, "tags"),
            *_strings(
                row, "color_names"
            ),  # only catalogues from before colours were dropped carry them
        ]
    )
    tokens = [token for token in re.split(r"[\W_]+", text.lower()) if token]
    return all(any(token.startswith(word) for token in tokens) for word in words)


def listing(
    paths: Paths, words: Sequence[str], command: str, options: Options, *, as_json: bool
) -> int:
    if not options.dry_run and catalogue.stale(paths):
        cmd_theme.write_index(paths, command, options)
    document = theme._read_json(paths.state, "themes.json")
    if document is theme._MISSING:
        raise TxnError("no catalogue; run othala theme index")
    rows = document.get("wallpapers") if isinstance(document, dict) else None
    queries = [word.lower() for word in words]
    matches = (
        [
            {key: value for key, value in row.items() if key != "thumb"}
            for row in rows
            if isinstance(row, dict) and _match(row, queries)
        ]
        if isinstance(rows, list)
        else []
    )
    if as_json:
        print(json.dumps(matches, indent=2, ensure_ascii=False))
    elif matches:
        for row in matches:
            id_ = row.get("id")
            print(
                f"{id_ if isinstance(id_, str) else '':<20} {', '.join(_strings(row, 'tags'))}"
            )
    elif words:
        raise TxnError(f"no wallpaper matches {' '.join(words)}")
    return 0
