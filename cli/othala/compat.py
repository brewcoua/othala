"""Check whether the CLI can read the config checkout."""

import logging
import os
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass
from errno import EINVAL, ELOOP, ENOTDIR
from os.path import isabs, join
from pathlib import PurePath

from . import __version__ as VERSION
from ._version_req import VersionRequirement
from .paths import PathError, Paths, display_path

CONFIG_SCHEMA = 9
_LOG = logging.getLogger(__name__)
_FILENAME = "othala.toml"


class CompatError(PathError):
    """An unreadable manifest or an incompatible checkout."""


@dataclass(frozen=True)
class Manifest:
    cli: VersionRequirement
    schema: int


def _os_error(error: OSError) -> str:
    return f"{error.strerror} (os error {error.errno})"


def _open_manifest(root: int, files: ExitStack) -> int:
    # Follow relative symlinks within the opened checkout, without a separate
    # check followed by an open that could resolve to a different target.
    parents = [root]
    parts = [_FILENAME]
    links = 0
    while True:
        part = parts.pop(0) or "."
        if part == "..":
            if len(parents) == 1:
                raise CompatError("a path led outside of the filesystem")
            parents.pop()
            part = "."
        if part == "." and parts:
            continue

        flags = os.O_PATH | os.O_DIRECTORY if parts else os.O_RDONLY
        try:
            fd = os.open(part, flags | os.O_NOFOLLOW, dir_fd=parents[-1])
        except OSError as error:
            if error.errno not in (ELOOP, ENOTDIR):
                raise
            try:
                target = os.readlink(part, dir_fd=parents[-1])
            except OSError as link_error:
                if link_error.errno == EINVAL:
                    raise error from None
                raise
            if isabs(target):
                raise CompatError("a path led outside of the filesystem") from None
            links += 1
            if links > 40:
                raise OSError(ELOOP, os.strerror(ELOOP)) from None
            parts = target.split("/") + parts
            continue

        files.callback(os.close, fd)
        if not parts:
            return fd
        parents.append(fd)


def read(paths: Paths) -> Manifest | None:
    """Read the manifest, or return None for a checkout that predates it."""
    filename = join(paths.root, _FILENAME)
    path = display_path(filename)
    with ExitStack() as files:
        try:
            root = os.open(paths.root, os.O_PATH | os.O_DIRECTORY)
        except OSError as error:
            raise CompatError(
                f"opening {display_path(paths.root)}: {_os_error(error)}"
            ) from error
        files.callback(os.close, root)
        try:
            fd = _open_manifest(root, files)
            source = files.enter_context(open(fd, "rb", closefd=False))
            data = source.read()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise CompatError(f"reading {path}: {_os_error(error)}") from error
        except CompatError as error:
            raise CompatError(f"reading {path}: {error}") from error

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        if error.reason == "unexpected end of data":
            reason = "incomplete utf-8 byte sequence"
        else:
            reason = f"invalid utf-8 sequence of {error.end - error.start} bytes"
        raise CompatError(
            f"decoding UTF-8 in {path}: {reason} from index {error.start}"
        ) from error

    try:
        # toml_edit accepts a BOM before the first key.
        document = tomllib.loads(text.removeprefix("\ufeff"))
        for field in document:
            if field not in ("cli", "schema"):
                raise ValueError(f"unknown field `{field}`, expected `cli` or `schema`")
        for field in ("cli", "schema"):
            if field not in document:
                raise ValueError(f"missing field `{field}`")
        cli = document["cli"]
        if not isinstance(cli, str):
            raise TypeError("`cli`: expected a semver requirement string")
        schema = document["schema"]
        if type(schema) is not int or not 0 <= schema < 2**32:
            raise ValueError("`schema`: expected u32")
        try:
            requirement = VersionRequirement.parse(cli)
        except ValueError as error:
            raise ValueError(
                f"`cli`: invalid semver requirement {cli!r}: {error}"
            ) from error
        return Manifest(requirement, schema)
    except (TypeError, ValueError) as error:
        file = PurePath(filename)
        home = PurePath(paths.home)
        shown = path
        if file.is_relative_to(home):
            shown = f"~/{display_path(str(file.relative_to(home)))}"
        raise CompatError(f"reading {shown}: {error}") from error


def check_manifest(manifest: Manifest) -> CompatError | None:
    """Return the diagnostic and hint for a mismatch, if any."""
    try:
        matches = manifest.cli.matches(VERSION)
    except ValueError:
        return None
    if not matches or manifest.schema > CONFIG_SCHEMA:
        return CompatError(
            f"the config checkout needs othala {manifest.cli}; this is {VERSION}",
            "run othala self update",
        )
    if manifest.schema < CONFIG_SCHEMA:
        return CompatError(
            f"the config checkout is at schema {manifest.schema}, "
            f"and othala {VERSION} reads schema {CONFIG_SCHEMA}",
            "run othala repo pull",
        )
    return None


def require(paths: Paths) -> None:
    """Raise if the config checkout cannot be read by this CLI."""
    manifest = read(paths)
    if manifest is None:
        _LOG.debug("no othala.toml in the config checkout; not checking compatibility")
    elif (mismatch := check_manifest(manifest)) is not None:
        raise mismatch
