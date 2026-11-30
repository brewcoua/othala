"""Unpacking `.tar.gz`, `.tar.xz` and `.zip` archives, entry by entry.

Every entry is written through `TxnFs` beneath the destination and nothing is
trusted to the libraries' own extraction. An entry is refused when its path is
absolute or has a `..`, when it would be written through a symlink the archive
made, when it is a symlink that is absolute or climbs out of the destination,
and when it is a hard link, device or other special file.
"""

import gzip
import stat
import tarfile
import zipfile
from typing import IO, Literal

from ._txn_fs import Loc, TxnFs

Format = Literal["tar_gz", "tar_xz", "zip"]
TOTAL_CAP = 4 << 30
LINK_CAP = 4096


class ArchiveError(OSError):
    pass


def format_of(name: str) -> Format | None:
    """The format a file name says, or None for a plain file."""
    lower = name.lower()
    if lower.endswith(".tar.gz"):
        return "tar_gz"
    if lower.endswith(".tar.xz"):
        return "tar_xz"
    if lower.endswith(".zip"):
        return "zip"
    return None


def is_gz(name: str) -> bool:
    """Whether a file name is a bare gzip of one file (`.gz` but not `.tar.gz`)."""
    lower = name.lower()
    return lower.endswith(".gz") and not lower.endswith(".tar.gz")


def gunzip(fs: TxnFs, source: Loc, dest: Loc, mode: int) -> None:
    """Decompress the gzip at `source` to the single file `dest`, atomically."""
    with gzip.open(fs.abs(source), "rb") as body:
        fs.write_stream(dest, body, TOTAL_CAP, mode, lambda _digest, _size: None)  # ty: ignore[invalid-argument-type]


class _Sink:
    def __init__(self, fs: TxnFs, root: Loc):
        self.fs, self.root = fs, root
        self.links: list[str] = []
        self.left = TOTAL_CAP

    def _path(self, raw: str) -> str | None:
        if raw.startswith("/") or "\0" in raw:
            raise ArchiveError(f"{raw}: an absolute or malformed path")
        parts = []
        for part in raw.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                raise ArchiveError(f"{raw}: climbs out with ..")
            parts.append(part)
        if not parts:
            return None
        rel = "/".join(parts)
        # Writing through a link would make the depth arithmetic below wrong.
        if any(rel.startswith(link + "/") for link in self.links):
            raise ArchiveError(f"{raw}: inside a symlink the archive made")
        return rel

    def _loc(self, rel: str) -> Loc:
        return Loc(self.root.root, f"{self.root.rel}/{rel}")

    def dir(self, raw: str, mode: int) -> None:
        if (rel := self._path(raw)) is not None:
            self.fs.mkdir(self._loc(rel), (mode & 0o777) | 0o700)

    def file(self, raw: str, mode: int, body: IO[bytes]) -> None:
        rel = self._path(raw)
        if rel is None:
            raise ArchiveError(f"{raw}: a file named like the destination")
        loc = self._loc(rel)
        self.fs.make_parents(loc, 0o755)
        size = 0

        def note(_digest: str, count: int) -> None:
            nonlocal size
            size = count

        self.fs.write_stream(loc, body, self.left, (mode & 0o777) | 0o600, note)
        self.left -= size

    def symlink(self, raw: str, target: str) -> None:
        rel = self._path(raw)
        if rel is None:
            raise ArchiveError(f"{raw}: a link named like the destination")
        depth = rel.count("/")
        climbs, descended = 0, False
        for part in target.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if descended:
                    raise ArchiveError(f"{raw} -> {target}: climbs after descending")
                climbs += 1
            else:
                descended = True
        if not target or target.startswith("/") or "\0" in target or climbs > depth:
            raise ArchiveError(f"{raw} -> {target}: leaves the destination")
        loc = self._loc(rel)
        self.fs.make_parents(loc, 0o755)
        self.fs.symlink(loc, target)
        self.links.append(rel)


def unpack(fs: TxnFs, archive: Loc, fmt: Format, dest: Loc) -> None:
    """Unpack `archive` into `dest`, which is created."""
    fs.mkdir(dest, 0o755)
    sink = _Sink(fs, dest)
    path = fs.abs(archive)
    if fmt == "zip":
        _unzip(path, sink)
    else:
        _untar(path, "r:gz" if fmt == "tar_gz" else "r:xz", sink)


def _untar(path: str, mode: Literal["r:gz", "r:xz"], sink: _Sink) -> None:
    try:
        with tarfile.open(path, mode) as archive:
            for member in archive:
                name = member.name
                try:
                    if member.isdir():
                        sink.dir(name, member.mode)
                    elif member.isreg():
                        body = archive.extractfile(member)
                        assert body is not None
                        sink.file(name, member.mode, body)
                    elif member.issym():
                        sink.symlink(name, member.linkname)
                    else:
                        raise ArchiveError(
                            f"{name}: a {_kind(member)} entry, which is not unpacked"
                        )
                except OSError as error:
                    raise ArchiveError(f"unpacking {name}: {error}") from error
    except (tarfile.TarError, EOFError) as error:
        raise ArchiveError(f"not a valid archive: {error}") from error


def _kind(member: tarfile.TarInfo) -> str:
    if member.islnk():
        return "Link"
    if member.isdev():
        return "Device"
    return "Other"


def _unzip(path: str, sink: _Sink) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename
                unix = (info.external_attr >> 16) & 0xFFFF
                mode = unix & 0o7777 if unix else 0o644
                try:
                    if info.is_dir():
                        sink.dir(name, mode)
                    elif stat.S_ISLNK(unix):
                        with archive.open(info) as link:
                            target = link.read(LINK_CAP).decode(
                                "utf-8", errors="replace"
                            )
                        sink.symlink(name, target)
                    else:
                        with archive.open(info) as body:
                            sink.file(name, mode, body)
                except OSError as error:
                    raise ArchiveError(f"unpacking {name}: {error}") from error
    except zipfile.BadZipFile as error:
        raise ArchiveError(f"not a valid zip: {error}") from error
