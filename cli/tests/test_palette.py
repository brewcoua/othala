"""Colour families and swatches from wallpaper pixels."""

import io
import unittest

import numpy as np
from PIL import Image

from othala import palette


class PaletteTests(unittest.TestCase):
    def png(self, pixels: np.ndarray) -> bytes:
        out = io.BytesIO()
        Image.fromarray(pixels.astype(np.uint8)).save(out, "PNG")
        return out.getvalue()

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
        # 70% dark blue, 25% orange, 5% white, across multiple batches.
        pixels = np.zeros((400, 400, 3), dtype=np.uint8)
        pixels[:, :280] = (20, 40, 120)
        pixels[:, 280:380] = (240, 140, 30)
        pixels[:, 380:] = (250, 250, 250)
        found = palette.of(self.png(pixels))
        self.assertEqual(found.names, ["blue", "orange"])
        self.assertEqual(found.colors, ["#142878", "#f08c1e", "#fafafa"])

    def test_a_dark_picture_says_so(self):
        found = palette.of(self.png(np.full((10, 10, 3), (60, 20, 90))))
        self.assertEqual(found.names, ["purple", "dark"])
