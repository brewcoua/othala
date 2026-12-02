"""Install and upgrade native packages without a desktop session."""

import io
import json
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from _twin import Machine, Side
from test_platform_assets import meta, png

from othala import __version__
from othala.assets import plasma_themes
from othala.cli import main as cli
from othala.context import Options, mutating
from othala.paths import Paths
from othala.sysio import net as _net
from othala.txn import engine as txn
from othala.ui.caps import PLAIN
from othala.workflow import setup as cmd_setup
from othala.workflow import steps as cmd_steps


class PlasmaThemes(unittest.TestCase):
    def setUp(self):
        names = {
            "wallhaven-rrl8rw",
            "wallhaven-1qkod1",
            "wallhaven-ml96zk",
            "wallhaven-og3p6m",
        }
        wallpapers = {name: meta(png()) for name in sorted(names | {"spare"})}
        self.side = Side(
            self,
            [],
            Machine(files={"repo/assets/wallpapers.json": json.dumps(wallpapers)}),
        )
        self.plasma = self.side.repo / "modules/desktop/plasma"
        self.plasma.mkdir(parents=True)
        (self.plasma / "module.json").write_text(
            '{"label":"Plasma","description":"Plasma"}'
        )
        repository = Path(__file__).resolve().parents[2]
        shutil.copytree(
            repository / "config/modules/desktop/plasma/look-and-feel",
            self.plasma / "look-and-feel",
        )
        self.xdg = self.side.home / "xdg"
        env = {**self.side.env, "XDG_DATA_HOME": str(self.xdg)}
        self.enterContext(patch.dict("os.environ", env, clear=True))
        self.paths = Paths.from_env()
        self.opened = self.enterContext(
            patch.object(_net, "_open", side_effect=lambda *_: io.BytesIO(png()))
        )
        self.store = txn.JournalStore(self.paths.state)
        self.live = self.xdg / "plasma/look-and-feel"
        self.wallpapers = self.side.home / ".local/share/wallpapers"

    def install(self, *, dry_run=False):
        options = Options(dry_run, True, True, PLAIN, lambda *args, **kwargs: None)
        with mutating(self.paths, options):
            plasma_themes.install(self.paths, "othala setup --only themes", options)

    def test_setup_command_and_legacy_progress(self):
        state = Path(self.paths.state)
        state.mkdir(parents=True, exist_ok=True)
        progress = state / "setup.json"
        progress.write_text(
            json.dumps(
                {
                    "version": __version__,
                    "done": [
                        "checkout",
                        "modules",
                        "assets",
                        "index",
                        "layout",
                        "theme",
                    ],
                }
            )
        )
        options = Options(True, True, True, PLAIN, lambda *args, **kwargs: None)
        todo, _ = cmd_steps.selected(
            self.paths,
            "setup",
            cmd_setup.ORDER,
            None,
            None,
            options,
            obsolete=("assets", "index", "layout", "theme"),
        )
        self.assertEqual(todo[0], "themes")
        args = ["setup", "--only", "themes", "--yes"]
        with patch("sys.stderr", new_callable=io.StringIO) as error:
            self.assertEqual(cli.main(args), 0, error.getvalue())
        self.assertEqual(
            json.loads(progress.read_text())["done"], ["checkout", "modules", "themes"]
        )

    def test_dry_run_fetch_install_retry_and_rollback(self):
        self.install(dry_run=True)
        self.opened.assert_not_called()
        self.assertFalse(self.xdg.exists())
        self.assertFalse(self.store.all())

        self.install()
        self.assertEqual(self.opened.call_count, 4)
        packages = sorted(p.name for p in self.live.iterdir())
        self.assertEqual(
            packages,
            [
                f"dev.othala.{n}.desktop"
                for n in ("aurora", "daybreak", "ember", "nocturne")
            ],
        )
        self.assertTrue(
            (self.wallpapers / "wallhaven-og3p6m/contents/images/7x2.png").is_file()
        )
        self.assertFalse((self.wallpapers / "spare").exists())
        self.assertFalse((self.side.home / ".config/kdeglobals").exists())
        self.assertEqual(
            sorted(p.name for p in (self.xdg / "color-schemes").iterdir()),
            ["OthalaDaybreak.colors", "OthalaEmber.colors", "OthalaNocturne.colors"],
        )
        fetch, install = self.store.all()

        self.install()
        self.assertEqual(self.opened.call_count, 4)
        self.assertEqual(self.store.all(), [fetch, install])

        txn.rollback(self.paths, install["id"])
        txn.rollback(self.paths, fetch["id"])
        self.assertEqual(list(self.live.iterdir()), [])
        self.assertFalse(self.wallpapers.exists())

    def test_upgrade_repairs_partial_install_and_preserves_package_id(self):
        package = "dev.othala.ember.desktop"
        filename = "contents/colors"
        installed = self.live / package / filename
        installed.parent.mkdir(parents=True)
        installed.write_text("partial")

        self.install()
        source = self.plasma / "look-and-feel" / package / filename
        self.assertEqual(installed.read_bytes(), source.read_bytes())
        old = source.read_bytes()
        source.write_bytes(old + b"\n")
        self.install()
        self.assertEqual(installed.read_bytes(), old + b"\n")
        txn.rollback(self.paths, self.store.all()[-1]["id"])
        self.assertEqual(installed.read_bytes(), old)

    def test_removes_preset_launchers_only_as_othala_wrote_them(self):
        apps = self.side.home / ".local/share/applications"
        apps.mkdir(parents=True)

        def launcher(name: str) -> str:
            return (
                f"[Desktop Entry]\nType=Application\nName=othala {name}\n"
                f"Comment=Switch to the {name} preset\n"
                f"Exec={self.side.home}/.local/bin/othala preset use {name}\n"
                "Icon=preferences-desktop-color\nTerminal=false\n"
                "Categories=Settings;\nKeywords=othala;theme;preset;"
            )

        ember = apps / "othala-preset-ember.desktop"
        ember.write_text(launcher("ember"))
        aurora = apps / "othala-preset-aurora.desktop"
        aurora.write_text(launcher("aurora") + "\n")
        edited = apps / "othala-preset-nocturne.desktop"
        edited.write_text(launcher("nocturne").replace("=false", "=true"))
        mine = apps / "othala-preset-mine.desktop"
        mine.write_text(launcher("mine"))

        self.install()
        self.assertEqual(
            sorted(p.name for p in apps.iterdir()),
            ["othala-preset-mine.desktop", "othala-preset-nocturne.desktop"],
        )
        txn.rollback(self.paths, self.store.all()[-1]["id"])
        self.assertEqual(ember.read_text(), launcher("ember"))
        self.assertEqual(aurora.read_text(), launcher("aurora") + "\n")


class ShippedPackages(unittest.TestCase):
    """The packages in the config checkout, against its wallpaper manifest."""

    def test_ids_files_and_wallpapers_agree_with_the_manifest(self):
        config = Path(__file__).resolve().parents[2] / "config"
        paths = Paths.from_env({"HOME": "/nonexistent", "OTHALA_ROOT": str(config)})
        wallpapers = {}
        for package in plasma_themes.sources(paths):
            directory = package.directory
            with self.subTest(package=directory.name):
                metadata = json.loads((directory / "metadata.json").read_text())
                self.assertEqual(metadata["KPlugin"]["Id"], directory.name)
                self.assertEqual(metadata["KPackageStructure"], "Plasma/LookAndFeel")
                for name in ("contents/colors", "contents/previews/preview.png"):
                    self.assertTrue((directory / name).is_file(), name)
            theme = directory.name.removeprefix("dev.othala.").removesuffix(".desktop")
            wallpapers[theme] = package.wallpaper
        manifest = json.loads((config / "assets/wallpapers.json").read_text())
        self.assertEqual(
            {
                theme: id_
                for id_, meta in manifest.items()
                for theme in meta.get("themes", [])
            },
            wallpapers,
        )
