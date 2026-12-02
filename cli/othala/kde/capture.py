"""Capture changes in the KConfig files managed by enabled modules."""

import os
from pathlib import PurePath

from ..commands import module as cmd_module
from ..link import merge
from ..modules import catalog as modules
from ..paths import Paths
from ..sysio import rooted as _theme_files
from ..txn.fs import Loc, TxnFs
from . import kconfig

_SHORTCUTS = ".config/kglobalshortcutsrc"


def _scan(text: str) -> list[kconfig.Entry]:
    """Read a live rc file: ignore localized keys, and drop flags."""
    out = []
    group = None
    for line in kconfig.rust_lines(text):
        if line.lstrip().startswith("["):
            header = kconfig._header(line.strip())
            group = tuple(header[0]) if header else None
        elif (
            group is not None
            and (key := kconfig._key_line(line)) is not None
            and (key.suffix is None or kconfig._is_flags(key.suffix))
        ):
            out.append(kconfig.Entry(group, key.base, line[key.eq + 1 :].lstrip()))
    return out


def _at_default(value: str) -> bool | None:
    """Compare the first two fields of `current,default,label`, skipping escaped commas."""
    start = 0
    escaped = False
    for i, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ",":
            if start:
                return value[: start - 1] == value[start:i]
            start = i + 1
    return None


def _captured(fragment: list[kconfig.Entry], live: str, saved: str | None) -> str:
    ours = {entry.id: entry.value for entry in fragment}
    before = (
        {entry.id: entry.value for entry in _scan(saved)} if saved is not None else {}
    )
    out = []
    seen = set()
    group = ""
    for entry in _scan(live):
        key = entry.id
        if key in seen:
            continue
        seen.add(key)
        named = ours.get(key)
        if named is not None:
            changed = named != entry.value
        elif saved is None:
            changed = _at_default(entry.value) is False
        else:
            changed = before.get(key) != entry.value
        if not changed:
            continue
        header = kconfig._group_name(entry.group)
        if header != group:
            group = header
            out.append(f"\n{header}\n")
        if named is not None:
            out.append(f"# fragment: {named}\n")
        out.append(f"{entry.key}={entry.value}\n")
    return "".join(out)


def capture(paths: Paths) -> str:
    fs = TxnFs(paths)
    all_ = modules.load_all(paths)
    distro = modules.distro(etc=fs.abs(Loc("etc", "")))
    fragments: dict[str, list[kconfig.Entry]] = {}
    for name in cmd_module.enabled(paths, all_, distro):
        module = modules.find(all_, name)
        for rel in merge.targets(paths, module):
            if PurePath(rel).suffix == ".json":
                continue
            source = os.path.relpath(os.path.join(module.dir, "merge", rel), paths.root)
            loc = Loc("repo", source)
            text = _theme_files.read(paths.root, source) or ""
            fragments.setdefault(rel, []).extend(kconfig.parse(fs.show(loc), text))

    out = []
    for rel, entries in sorted(fragments.items()):
        shown = fs.show(Loc("home", rel))
        live = _theme_files.read(paths.home, rel) or ""
        saved = _theme_files.read(paths.state, f"merged/{rel}")
        if rel != _SHORTCUTS and saved is None:
            out.append(f"# {shown}: no copy from a link yet; run `othala link` first\n")
            continue
        body = _captured(entries, live, None if rel == _SHORTCUTS else saved)
        if body:
            out.append(f"# {shown}\n{body}")
    return "".join(out)
