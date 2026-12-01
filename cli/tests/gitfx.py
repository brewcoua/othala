"""Git fixtures built once and copied: a repository is a directory, and only a few of its files hold its own path.

A test that needs repositories (a seed, clones of it, a checkout with a history)
builds them once, in a template directory, and each test starts from `copy(...)`
of it: the tree is copied as it is, links included, and the template's path is
rewritten in what git keeps beside its objects (`config` has the remote's path,
the reflogs the clone's). The objects, the refs and the commit ids are the
template's, so a test sees the same repositories as if it had built them.
"""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_BIG = 1 << 16


_TEMPLATES: list[Path] = []


def template() -> Path:
    """A new directory that lives until the process ends."""
    path = Path(tempfile.mkdtemp(prefix="othala-fixture-")).resolve()
    _TEMPLATES.append(path)
    return path


def copy(
    source: Path, destination: Path, *, also: tuple[tuple[Path, Path], ...] = ()
) -> None:
    """`source` as `destination`, with `source`'s path rewritten as `destination`'s inside every git directory.

    `also` pairs the paths of other trees the repositories point at (a clone's
    remote) with where their copies are.
    """
    shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)
    moves = [
        (str(a).encode(), str(b).encode()) for a, b in ((source, destination), *also)
    ]
    if _is_git_dir(destination):
        _rewrite(destination, moves)
    for directory, names, _ in os.walk(destination):
        base = Path(directory)
        keep = []
        for name in names:
            if _is_git_dir(base / name):
                _rewrite(base / name, moves)
            else:
                keep.append(name)
        names[:] = keep


def _is_git_dir(path: Path) -> bool:
    return (path / "objects").is_dir() and (path / "HEAD").is_file()


def _rewrite(git_dir: Path, moves: list[tuple[bytes, bytes]]) -> None:
    for directory, names, files in os.walk(git_dir):
        names[:] = [n for n in names if n != "objects"]
        for name in files:
            path = Path(directory, name)
            if path.is_symlink() or path.stat().st_size > _BIG:
                continue
            data = path.read_bytes()
            changed = data
            for old, new in moves:
                changed = changed.replace(old, new)
            if changed != data:
                path.write_bytes(changed)


def _clean() -> None:
    for path in _TEMPLATES:
        shutil.rmtree(path, ignore_errors=True)


atexit.register(_clean)
