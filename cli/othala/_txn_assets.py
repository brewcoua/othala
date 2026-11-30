"""The Rust wallpaper `fetch` journal op."""

import hashlib
import io
import os
import stat
from collections.abc import Callable, Mapping
from typing import Any, Literal

from PIL import Image

from . import _net, _theme_files
from ._txn_fs import Loc, TxnFs
from ._txn_op import Action, TxnError, missing_dirs, path_undo
from ._txn_pkg import _text

PACKAGES = ".local/share/wallpapers"
_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
Local = Literal["missing", "ok", "corrupt"]


def package(id_: str) -> Loc:
    return Loc.parse({"root": "home", "rel": f"{PACKAGES}/{id_}"})


def package_image(fs: TxnFs, dest: Loc) -> Loc | None:
    root = fs.abs(Loc(dest.root, ""))
    directory = f"{dest.rel}/contents/images"
    try:
        for name in _theme_files.names(root, directory):
            rel = f"{directory}/{name}"
            meta = _theme_files.metadata(root, rel)
            if meta is not None and stat.S_ISREG(meta.st_mode):
                return Loc(dest.root, rel)
    except _theme_files.ThemeError as error:
        raise TxnError(str(error)) from error
    return None


def local(fs: TxnFs, loc: Loc, checksum: str) -> Local:
    root = fs.abs(Loc(loc.root, ""))
    try:
        with _theme_files._rooted_open(
            root, loc.rel, os.O_RDONLY | os.O_NONBLOCK, "reading"
        ) as fd:
            if fd is None:
                return "missing"
            with open(fd, "rb", closefd=False) as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
    except _theme_files.ThemeError as error:
        raise TxnError(str(error)) from error
    return "ok" if digest == checksum.lower() else "corrupt"


def state(fs: TxnFs, dest: Loc, checksum: str) -> Local:
    image = package_image(fs, dest)
    return "missing" if image is None else local(fs, image, checksum)


def corrupt(id_: str) -> str:
    return (
        f"{id_}: the local file does not match its checksum; "
        "delete it and fetch again, or fix the manifest"
    )


def image_name(id_: str, data: bytes, ext: str, *, decode: bool = False) -> str:
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            if decode:
                if (
                    image.width * image.height * max(len(image.getbands()), 4)
                    > 512 << 20
                ):
                    raise ValueError("image is too large to decode")
                image.load()
            return f"{image.width}x{image.height}.{ext}"
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise TxnError(f"{id_}: not an image: {error}") from error


def _locations(spec: Mapping[str, Any]) -> tuple[Loc, Loc, Loc]:
    dest = Loc.parse(spec["dest"])
    if dest != package(_text(spec, "id")):
        raise ValueError("fetch must use the wallpaper's package directory")
    ext = _text(spec, "ext")
    if "/" in ext or "\0" in ext:
        raise ValueError("expected a wallpaper image extension")
    return (
        dest,
        Loc(dest.root, f"{dest.rel}/contents/images/download.{ext}"),
        Loc(dest.root, f"{dest.rel}/metadata.json"),
    )


def fetch_action(fs: TxnFs, spec: Mapping[str, Any]) -> Action:
    dest, part, metadata_loc = _locations(spec)
    id_, url, ext, metadata, checksum = (
        _text(spec, key) for key in ("id", "url", "ext", "metadata", "sha256")
    )
    size = spec["bytes"]
    if type(size) is not int or not 0 <= size < 2**64:
        raise ValueError("expected an unsigned wallpaper byte count")
    images = part.parent()
    assert images is not None

    def already_done() -> bool:
        missing_dirs(fs, dest)
        found = state(fs, dest, checksum)
        if found == "corrupt":
            raise TxnError(corrupt(id_))
        return found == "ok"

    def prepare(_txn_id: str, _index: int) -> dict[str, Any]:
        return path_undo(missing_dirs(fs, part))

    def apply(_: dict[str, Any]) -> str | None:
        fs.mkdir(images)
        try:
            _net.fetch(
                fs, url, part, size, 0o644, sha256=checksum, size=size, timeout=120
            )
        except OSError as error:
            raise TxnError(f"{id_}: download failed ({url}): {error}") from error
        name = image_name(id_, fs.read_file(part), ext)
        fs.rename(part, Loc(dest.root, f"{images.rel}/{name}"))
        fs.write_file(metadata_loc, metadata.encode(), 0o644)
        return None

    def verify() -> None:
        if state(fs, dest, checksum) != "ok":
            raise TxnError(f"{id_}: the fetched file does not match its checksum")

    return Action(
        {
            "op": "fetch",
            "id": id_,
            "url": url,
            "dest": dest.wire(),
            "ext": ext,
            "metadata": metadata,
            "sha256": checksum,
            "bytes": size,
        },
        lambda: f"fetch {id_} from {url}",
        already_done,
        prepare,
        apply,
        verify,
    )


def revert_fetch(
    fs: TxnFs, _txn: str, _index: int, op: dict[str, Any], undo: dict[str, Any]
) -> Callable[[], None]:
    dest, part, metadata = _locations(op)
    if undo["undo"] != "path" or undo["prev"] != {"was": "absent"}:
        raise ValueError("invalid wallpaper fetch undo record")
    made = [Loc.parse(loc) for loc in undo["made"]]
    if any(
        loc.root != dest.root or not part.rel.startswith(loc.rel + "/") for loc in made
    ):
        raise ValueError("wallpaper fetch undo has a directory outside its parents")

    def revert() -> None:
        for loc in (package_image(fs, dest), part, metadata):
            if loc is not None and fs.exists(loc):
                fs.unlink(loc)
        fs.remove_made(made)

    return revert


BUILDERS = {"fetch": fetch_action}
REVERTERS = {"fetch": revert_fetch}
