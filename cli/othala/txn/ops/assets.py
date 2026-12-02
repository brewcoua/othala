"""The Rust wallpaper `fetch` journal op."""

import hashlib
import os
import stat
from collections.abc import Callable, Mapping
from typing import Any, Literal

from ...sysio import net as _net
from ...sysio import rooted as _theme_files
from ..fs import Loc, TxnFs
from ..op import Action, TxnError, missing_dirs, path_undo
from .pkg import _text

PACKAGES = ".local/share/wallpapers"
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


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
        elif marker == 0x01 or 0xD0 <= marker <= 0xD8:  # no length
            i += 2
        elif marker in (0xC0, 0xC1, 0xC2):
            if i + 9 > len(data):
                return None
            return int.from_bytes(data[i + 7 : i + 9]), int.from_bytes(
                data[i + 5 : i + 7]
            )
        elif marker == 0xDA:  # the pixels start; no frame header came first
            return None
        else:
            i += 2 + int.from_bytes(data[i + 2 : i + 4])
    return None


def _webp_size(data: bytes) -> tuple[int, int] | None:
    kind, le = data[12:16], lambda a, n: int.from_bytes(data[a : a + n], "little")
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a" and len(data) >= 30:
        return le(26, 2) & 0x3FFF, le(28, 2) & 0x3FFF
    if kind == b"VP8L" and data[20:21] == b"\x2f" and len(data) >= 25:
        bits = le(21, 4)
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8X" and len(data) >= 30:
        return le(24, 3) + 1, le(27, 3) + 1
    return None


def _size(data: bytes) -> tuple[int, int] | None:
    """Width and height from the header, without decoding: KDE picks the image by the size in its name."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        return int.from_bytes(data[16:20]), int.from_bytes(data[20:24])
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data.startswith(b"\xff\xd8"):
        return _jpeg_size(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp_size(data)
    return None


def image_name(id_: str, data: bytes, ext: str) -> str:
    size = _size(data)
    if size is None or 0 in size:
        raise TxnError(f"{id_}: not an image: no readable PNG, JPEG, GIF or WebP size")
    return f"{size[0]}x{size[1]}.{ext}"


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
