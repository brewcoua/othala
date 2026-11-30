"""Wallpaper thumbnails and palettes against what the Rust binary makes of the same images.

Rust builds the catalogue (`theme index`) in a throwaway HOME; Python decodes
the same source files and must land on the same pixels and the same colours.
The PNG bytes are not compared: the two encoders compress differently.
JPEG decoders round differently too, so those are held to a few levels.
"""

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from test_render_parity import RUST

from othala import palette, thumbs

CLI = Path(__file__).resolve().parents[1]
FIXTURE = CLI / "tests/fixtures/config"


def gradient(width: int, height: int, seed: int = 0) -> Image.Image:
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 255, width)[None, :, None]
    y = np.linspace(0, 255, height)[:, None, None]
    pixels = np.concatenate(
        [
            np.broadcast_to(x, (height, width, 1)),
            np.broadcast_to(y, (height, width, 1)),
            np.broadcast_to((x + y) / 2, (height, width, 1)),
        ],
        axis=2,
    )
    pixels = pixels + rng.integers(0, 40, pixels.shape)
    return Image.fromarray(pixels.clip(0, 255).astype(np.uint8))


def encoded(image: Image.Image, fmt: str, **options) -> bytes:
    out = io.BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


class PaletteTests(unittest.TestCase):
    def png(self, pixels: np.ndarray) -> bytes:
        return encoded(Image.fromarray(pixels.astype(np.uint8)), "PNG")

    def test_names_families_by_hue_and_lightness(self):
        cases = {
            (220, 30, 30): "red",
            (240, 140, 30): "orange",
            (110, 60, 20): "brown",
            (230, 210, 40): "yellow",
            (40, 170, 60): "green",
            (30, 170, 170): "teal",
            (30, 80, 220): "blue",
            (130, 40, 200): "purple",
            (230, 60, 170): "pink",
            (10, 10, 14): "black",
            (128, 128, 128): "grey",
            (245, 245, 240): "white",
        }
        for rgb, name in cases.items():
            with self.subTest(name=name):
                found = palette.of(self.png(np.full((4, 4, 3), rgb)))
                self.assertEqual(found.names[0], name)

    def test_mostly_one_colour_leads_and_small_ones_are_not_named(self):
        # 70% dark blue, 25% orange, 5% white.
        pixels = np.zeros((100, 100, 3))
        pixels[:, :70] = (20, 40, 120)
        pixels[:, 70:95] = (240, 140, 30)
        pixels[:, 95:] = (250, 250, 250)
        found = palette.of(self.png(pixels))
        self.assertEqual(found.names, ["blue", "orange"])
        self.assertEqual(found.colors, ["#142878", "#f08c1e", "#fafafa"])

    def test_a_dark_picture_says_so(self):
        found = palette.of(self.png(np.full((10, 10, 3), (60, 20, 90))))
        self.assertEqual(found.names, ["purple", "dark"])


class ThumbnailTests(unittest.TestCase):
    def test_covers_the_frame_from_the_centre(self):
        # Tall: red top, blue middle, green bottom. The crop keeps the middle.
        pixels = np.zeros((300, 100, 3), np.uint8)
        pixels[:100] = (255, 0, 0)
        pixels[100:200] = (0, 0, 255)
        pixels[200:] = (0, 255, 0)
        out = Image.open(
            io.BytesIO(thumbs.render(encoded(Image.fromarray(pixels), "PNG")))
        )
        self.assertEqual(out.size, (480, 270))
        self.assertEqual(out.getpixel((240, 135)), (0, 0, 255))

    def test_garbage_is_an_error(self):
        with self.assertRaises(Exception):  # noqa: B017 - any decode error will do
            thumbs.render(b"not an image")


@unittest.skipUnless(RUST.is_file(), "needs the Rust binary")
class RustParityTests(unittest.TestCase):
    def test_the_same_pixels_and_colours_as_rust(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home, repo, stubs = sandbox / "home", sandbox / "repo", sandbox / "bin"
        home.mkdir()
        stubs.mkdir()
        (sandbox / "run").mkdir()
        shutil.copytree(FIXTURE, repo)
        exif = Image.Exif()
        exif[0x0112] = 6
        jpeg = {"quality": 92}
        images = {
            "rgb-wide": (encoded(gradient(1000, 700), "PNG"), "png", 0),
            "rgb-4k": (encoded(gradient(3840, 2160), "PNG"), "png", 0),
            "rgba-tall": (
                encoded(gradient(700, 1000).convert("RGBA"), "PNG"),
                "png",
                0,
            ),
            "gray": (encoded(gradient(900, 900).convert("L"), "PNG"), "png", 0),
            "gray-alpha": (encoded(gradient(900, 500).convert("LA"), "PNG"), "png", 0),
            "palette": (encoded(gradient(777, 555).convert("P"), "PNG"), "png", 0),
            "odd": (encoded(gradient(1001, 563), "PNG"), "png", 0),
            "exact": (encoded(gradient(960, 540), "PNG"), "png", 0),
            "sliver": (encoded(gradient(480, 4000), "PNG"), "png", 0),
            "small-tall": (encoded(gradient(100, 300), "PNG"), "png", 0),
            "small-wide": (encoded(gradient(300, 100), "PNG"), "png", 0),
            "tiny": (encoded(gradient(40, 20), "PNG"), "png", 0),
            "webp": (encoded(gradient(1500, 900), "WEBP", lossless=True), "webp", 0),
            "gif": (encoded(gradient(800, 450).convert("P"), "GIF"), "gif", 0),
            "jpeg": (encoded(gradient(1920, 1080), "JPEG", **jpeg), "jpg", 4),
            "jpeg-turned": (
                encoded(gradient(1280, 720), "JPEG", exif=exif, **jpeg),
                "jpg",
                4,
            ),
        }
        manifest = json.loads((repo / "assets/wallpapers.json").read_text())
        for name, (data, extension, _) in images.items():
            package = home / f".local/share/wallpapers/{name}/contents/images"
            package.mkdir(parents=True)
            (package / f"image.{extension}").write_bytes(data)
            manifest[name] = {
                "source_url": "x",
                "sha256": "0" * 64,
                "bytes": len(data),
                "themes": [],
                "attribution": "a",
                "tags": [],
            }
        (repo / "assets/wallpapers.json").write_text(json.dumps(manifest))
        env = {
            "HOME": str(home),
            "OTHALA_ROOT": str(repo),
            "PATH": str(stubs),
            "LC_ALL": "C",
            "NO_COLOR": "1",
            "XDG_RUNTIME_DIR": str(sandbox / "run"),
            "TMPDIR": str(sandbox),
        }
        done = subprocess.run(
            [RUST, "theme", "index"], env=env, capture_output=True, check=False
        )
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        catalogue = json.loads((home / ".local/state/othala/themes.json").read_text())
        listed = {w["id"]: w for w in catalogue["wallpapers"]}
        for name, (data, _, tolerance) in images.items():
            with self.subTest(image=name):
                rust = Image.open(listed[name]["thumb"])
                python = Image.open(io.BytesIO(thumbs.render(data)))
                self.assertEqual((rust.mode, rust.size), (python.mode, python.size))
                difference = np.abs(
                    np.asarray(rust).astype(int) - np.asarray(python).astype(int)
                )
                self.assertLessEqual(difference.max(), tolerance)
                found = palette.of(Path(listed[name]["thumb"]).read_bytes())
                self.assertEqual(found.colors, listed[name]["colors"])
                self.assertEqual(found.names, listed[name]["color_names"])
                if tolerance == 0:
                    self.assertEqual(
                        palette.of(thumbs.render(data)).colors, listed[name]["colors"]
                    )
