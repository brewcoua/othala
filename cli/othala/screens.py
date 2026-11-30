"""The monitors Plasma shows now, from `kscreen-doctor`, for the wallpaper modes (config repo SPECS.md §5.1)."""

import json
import os
import subprocess
from dataclasses import dataclass
from typing import Any

from ._theme_files import ThemeError
from .snapshot import _ALLOWED_ENV, _which


@dataclass
class Monitor:
    """A connected output, as much of it as the wallpaper layout reads."""

    name: str
    x: int
    y: int
    disabled: bool
    # 1 is the primary.
    priority: int


def _kscreen() -> list[dict[str, Any]]:
    """The connected outputs `kscreen-doctor -j` lists."""
    executable = _which("kscreen-doctor")
    if executable is None:
        raise ThemeError(
            "kscreen-doctor is not installed (not found on PATH): cannot find binary path"
        )
    env = {
        key: value
        for key, value in os.environ.items()
        if key in _ALLOWED_ENV or key.startswith(("LC_", "XDG_", "OTHALA_"))
    }
    try:
        result = subprocess.run(
            [executable, "-j"],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise ThemeError(f"kscreen-doctor -j: {error.strerror}") from error
    if result.returncode != 0:
        why = next(
            (
                line.strip()
                for line in result.stderr.decode(errors="replace").splitlines()
                if line.strip()
            ),
            "",
        )
        code = f"status {result.returncode}" if result.returncode > 0 else "a signal"
        raise ThemeError(
            f"kscreen-doctor -j failed with {code}" + (f": {why}" if why else "")
        )
    try:
        outputs = json.loads(result.stdout)["outputs"]
        for output in outputs:
            str(output["name"])
            bool(output["connected"])
            bool(output["enabled"])
            output["pos"]["x"], output["pos"]["y"]
        return [output for output in outputs if output["connected"]]
    except (ValueError, KeyError, TypeError) as error:
        raise ThemeError(f"reading kscreen-doctor: {error}") from error


def all_monitors() -> list[Monitor]:
    """Every connected monitor, the disabled ones included."""
    return [
        Monitor(
            o["name"],
            o["pos"]["x"],
            o["pos"]["y"],
            not o["enabled"],
            o.get("priority", 0),
        )
        for o in _kscreen()
    ]


def primary() -> str | None:
    """The primary, by output name: the priority-1 output, which KScreen keeps."""
    try:
        return next((o["name"] for o in _kscreen() if o.get("priority", 0) == 1), None)
    except ThemeError:
        return None


def enabled(monitors: list[Monitor], primary_name: str | None) -> list[Monitor]:
    """The monitors showing a picture, the primary first: `primary_name` when it is one of them, else the one at 0,0, else the first KScreen lists."""
    shown = [m for m in monitors if not m.disabled]
    index = next((i for i, m in enumerate(shown) if m.name == primary_name), None)
    if index is None:
        index = next((i for i, m in enumerate(shown) if m.x == 0 and m.y == 0), None)
    if index is not None:
        shown.insert(0, shown.pop(index))
    return shown
