"""Install the native Plasma Global Themes supplied by the Plasma module."""

import configparser
from pathlib import Path
from typing import NamedTuple

from ..commands.txn import Options
from ..modules import catalog as modules
from ..paths import PathError, Paths
from ..txn import engine as txn
from ..txn.fs import Loc
from . import store as assets

_LAYOUT = "contents/layouts/org.kde.plasma.desktop-layout.js"
# What the retired `actions` emitter wrote for each shipped preset.
_PRESET_LAUNCHER = """[Desktop Entry]
Type=Application
Name=othala {name}
Comment=Switch to the {name} preset
Exec={home}/.local/bin/othala preset use {name}
Icon=preferences-desktop-color
Terminal=false
Categories=Settings;
Keywords=othala;theme;preset;"""


class ThemePackage(NamedTuple):
    directory: Path
    wallpaper: str
    scheme: str


def sources(paths: Paths) -> list[ThemePackage]:
    """Return each package directory and the IDs declared in its defaults."""
    plasma = modules.find(modules.load_all(paths), "plasma")
    root = Path(plasma.dir, "look-and-feel")
    packages = []
    for package in sorted(root.glob("dev.othala.*.desktop")):
        defaults = configparser.ConfigParser(interpolation=None)
        try:
            with (package / "contents/defaults").open(encoding="utf-8") as file:
                defaults.read_file(file)
            wallpaper = defaults["Wallpaper"]["Image"]
            scheme = defaults["kdeglobals][General"]["ColorScheme"]
        except (configparser.Error, KeyError) as error:
            raise PathError(f"{package}: invalid theme defaults ({error})") from error
        packages.append(ThemePackage(package, wallpaper, scheme))
    if not packages:
        raise PathError(f"no Plasma Global Themes in {root}")
    return packages


def install(paths: Paths, command: str, options: Options) -> None:
    packages = sources(paths)
    layout = (
        packages[0].directory.parent / "dev.othala.desktop" / _LAYOUT
    ).read_bytes()
    files_to_install: dict[Loc, bytes] = {}
    schemes: dict[str, bytes] = {}
    for package, _, scheme in packages:
        files = {
            "contents/defaults": (package / "contents/defaults").read_bytes(),
            "contents/colors": (package / "contents/colors").read_bytes(),
            "contents/previews/preview.png": (
                package / "contents/previews/preview.png"
            ).read_bytes(),
            _LAYOUT: layout,
            "metadata.json": (package / "metadata.json").read_bytes(),
        }
        for relative, content in files.items():
            # KDE discovers the package by its metadata. Write it after the content.
            loc = Loc("plasma_themes", f"{package.name}/{relative}")
            files_to_install[loc] = content
        colors = files["contents/colors"]
        if schemes.setdefault(scheme, colors) != colors:
            raise PathError(f"Plasma themes disagree on the {scheme} palette")
    # The standalone Colors picker discovers schemes separately from Global Themes.
    for scheme, colors in schemes.items():
        loc = Loc("plasma_colors", f"{scheme}.colors")
        files_to_install[loc] = colors
    assets.fetch(
        paths,
        tuple(dict.fromkeys(package.wallpaper for package in packages)),
        command,
        options,
        check_fonts=False,
    )
    ops: list[dict[str, object]] = [
        {"op": "write_file", "loc": loc.wire(), "mode": 0o644, "content": content}
        for loc, content in files_to_install.items()
    ]
    for package in packages:
        name = package.directory.name.removeprefix("dev.othala.").removesuffix(
            ".desktop"
        )
        loc = Loc("home", f".local/share/applications/othala-preset-{name}.desktop")
        launcher = Path(paths.home, loc.rel)
        # A launcher someone edited is theirs, so only an untouched one goes.
        if launcher.is_file() and launcher.read_text(errors="replace").removesuffix(
            "\n"
        ) == _PRESET_LAUNCHER.format(name=name, home=paths.home):
            ops.append({"op": "remove", "loc": loc.wire(), "prune_up_to": None})
    txn.run(
        paths,
        "themes",
        command,
        ops,
        dry_run=options.dry_run,
        locked=not options.dry_run,
        report=True,
    )
