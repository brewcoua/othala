"""Python rendering against the Rust binary, on a temp copy of the real config payload.

Needs `cli/target/debug/othala`; skipped without it. Each case applies a preset
with Rust in a throwaway HOME, then asks Python to resolve and render the same
theme and compares bytes: the state file, every emitter's output as `emit <app>
--stdout` prints it, and every file `preset use` wrote.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from othala import modules
from othala.paths import Paths
from othala.render import emitters, render
from othala.resolve import (
    local_overrides,
    read_local,
    resolve,
    state_bytes,
)

CLI = Path(__file__).resolve().parents[1]
RUST = CLI / "target/debug/othala"
CONFIG = CLI.parent / "config"
# Programs a reload hook may reach: stubs earlier on PATH keep the session untouched.
STUBS = (
    "gsettings",
    "makoctl",
    "pkill",
    "bat",
    "tmux",
    "nvim",
    "plasma-apply-colorscheme",
    "plasma-apply-wallpaperimage",
    "qdbus6",
    "kwriteconfig6",
)

KDEGLOBALS = (
    "# mine\n[General]\nColorScheme=Old\nMine = 1\nfont=Foo,10\n\n"
    "[KDE]\nWidgetStyle=Breeze\n\n[WM]\nactiveBackground=1,2,3\n"
)
KCMINPUTRC = "[Mouse]\ncursorTheme=Mine\n"


def catalogue_without_thumbnails(contents: bytes) -> dict:
    """Compare all catalogue fields shared by Rust and Python.

    Rust still stores a thumbnail and the colours worked out from it; Python
    does neither.
    """
    document = json.loads(contents)
    for wallpaper in document["wallpapers"]:
        for key in ("thumb", "colors", "color_names"):
            wallpaper.pop(key, None)
    for preset in document["presets"]:
        preset["wallpaper"].pop("thumb", None)
    return document


@unittest.skipUnless(RUST.is_file() and CONFIG.is_dir(), "needs the Rust binary")
class ParityTests(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = sandbox / "home"
        self.root = sandbox / "config"
        shutil.copytree(CONFIG, self.root, symlinks=True)
        stubs = sandbox / "stubs"
        stubs.mkdir()
        for name in (*STUBS, "pgrep"):
            stub = stubs / name
            stub.write_text(f"#!/bin/sh\nexit {1 if name == 'pgrep' else 0}\n")
            stub.chmod(0o755)
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{stubs}:/usr/bin:/bin",
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "TMUX_TMPDIR": str(sandbox / "run"),
            "OTHALA_ROOT": str(self.root),
            "LANG": "C",
            "NO_COLOR": "1",
        }
        (sandbox / "run").mkdir()
        self.home.mkdir()
        self.paths = Paths.from_env(self.env)
        self.names = [m.name for m in modules.load_all(self.paths)]
        self.local = self.home / ".config/othala/local.toml"
        self.local.parent.mkdir(parents=True)
        listed = ", ".join(f'"{n}"' for n in self.names)
        self.local.write_text(f"[modules]\nenabled = [{listed}]\n")

    def rust(self, *args: str) -> bytes:
        done = subprocess.run(
            [RUST, *args], env=self.env, capture_output=True, check=False
        )
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        return done.stdout

    def state_file(self) -> Path:
        return self.home / ".local/state/othala/theme.json"

    def stdout_of(self, name: str, rendered) -> bytes:
        """What `emit <app> --stdout` prints for these files."""
        out = b""
        many = len(rendered.files) > 1
        for i, written in enumerate(rendered.files):
            if many:
                out += (b"" if i == 0 else b"\n") + f"==> {written.path} <==\n".encode()
            out += written.content
        return out

    def python_state(self, preset: str, applied_at: str):
        overrides = local_overrides(read_local(self.paths))
        return resolve(self.paths, preset, None, overrides, applied_at=applied_at)

    def compare(self, preset: str):
        rust_state = self.state_file().read_bytes()
        applied_at = json.loads(rust_state)["applied_at"]
        resolved = self.python_state(preset, applied_at)
        self.assertEqual(state_bytes(resolved.state).decode(), rust_state.decode())
        compared = 0
        for emitter in emitters(self.paths, self.names):
            rendered = render(self.paths, emitter, resolved.state)
            expected = self.rust("emit", emitter.name, "--stdout")
            self.assertEqual(
                self.stdout_of(emitter.name, rendered).decode(),
                expected.decode(),
                f"emit {emitter.name} for {preset}",
            )
            for written in rendered.files:
                self.assertEqual(
                    Path(written.path).read_bytes().decode(),
                    written.content.decode(),
                    written.path,
                )
                self.assertEqual(
                    Path(written.path).stat().st_mode & 0o777, written.mode & 0o777
                )
                compared += 1
        return compared

    def test_every_shipped_preset(self):
        presets = sorted(
            p.name for p in (self.root / "presets").iterdir() if p.is_dir()
        )
        self.assertGreaterEqual(len(presets), 4)
        total = 0
        for preset in presets:
            with self.subTest(preset=preset):
                self.rust("preset", "use", preset)
                total += self.compare(preset)
        self.assertGreater(total, 40)
        print(f"\n{total} generated files compared across {len(presets)} presets")

    def test_every_scheme_through_an_override(self):
        schemes = sorted(p.stem for p in (self.root / "schemes").glob("*.json"))
        self.rust("preset", "use", "ember")
        for scheme in schemes:
            with self.subTest(scheme=scheme):
                self.rust("theme", "set", "scheme", scheme)
                self.compare("ember")

    def test_overrides_and_rounding(self):
        self.rust("preset", "use", "nocturne")
        for args in (
            ["shape.radius", "5"],
            ["shape.radius", "7", "shape.opacity", "0.5"],
            ["shape.opacity", "1.0", "shape.blur", "false"],
            ["fonts.size", "12.5", "fonts.ui", "Noto Sans"],
            ["colors.primary", "#FF0066", "colors.ansi3", "#010203"],
        ):
            with self.subTest(args=args):
                self.rust("theme", "set", *args)
                self.compare("nocturne")

    def test_a_merged_output_sets_its_keys_and_keeps_the_rest(self):
        config = self.home / ".config"
        config.mkdir(exist_ok=True)
        (config / "kdeglobals").write_text(KDEGLOBALS)
        (config / "kcminputrc").write_text(KCMINPUTRC)
        before = {n: (config / n).read_text() for n in ("kdeglobals", "kcminputrc")}
        self.rust("preset", "use", "ember")
        state = self.python_state("ember", "2026-01-01T00:00:00Z").state
        # Python merges into the files as they were, which Rust has now rewritten:
        # restore them to compare the first merge, then the second (a no-op).
        for name, text in before.items():
            current = (config / name).read_text()
            (config / name).write_text(text)
            kde = next(e for e in emitters(self.paths, self.names) if e.name == "kde")
            wrote = {
                Path(w.path).name: w.content.decode()
                for w in render(self.paths, kde, state).files
            }
            self.assertEqual(wrote[name], current, name)
            self.assertNotEqual(current, text)
            if name == "kdeglobals":
                self.assertIn("# mine\n[General]", current)
                self.assertIn("Mine = 1", current)
            (config / name).write_text(current)
        self.compare("ember")

    def test_librewolf_profiles(self):
        profile = self.home / ".librewolf/p1.default"
        profile.mkdir(parents=True)
        (self.home / ".librewolf/profiles.ini").write_text(
            "[Profile1]\nName=gone\nIsRelative=1\nPath=gone.default\n\n"
            "[Profile0]\nName=default\nIsRelative=1\nPath=p1.default\nDefault=1\n"
            f"\n[Profile2]\nName=abs\nIsRelative=0\nPath={self.home}/.librewolf/p1.default\n"
        )
        self.rust("preset", "use", "aurora")
        self.assertTrue((profile / "chrome/userChrome.css").is_file())
        self.compare("aurora")

    def test_a_wallpaper_in_its_package(self):
        presets = self.root / "presets"
        wallpaper = next(
            json.loads((p / "preset.json").read_text())["wallpaper"]
            for p in sorted(presets.iterdir())
            if p.is_dir() and "wallpaper" in (p / "preset.json").read_text()
        )
        images = self.home / ".local/share/wallpapers" / wallpaper / "contents/images"
        images.mkdir(parents=True)
        (images / "1920x1080.png").write_bytes(b"not really a png")
        for preset in ("ember", "nocturne"):
            self.rust("preset", "use", preset)
            self.compare(preset)


if __name__ == "__main__":
    unittest.main()
