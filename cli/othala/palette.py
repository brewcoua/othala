"""A wallpaper's colours, so wallpapers can be searched by feel (docs/cli.md#the-catalogue).

Every pixel of the image falls into one of a dozen named families, by hue
for a colourful pixel and by lightness for a neutral one. The families that
cover enough of the picture are its names; the average of each of the biggest
is a swatch.
"""

import io
import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

# The share of the picture a family needs before the picture is called by it.
NAMED = 0.08
# The share a family needs to be a swatch at all, and how many are kept.
SWATCH = 0.02
SWATCHES = 5
_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
# Bound the size of the working arrays when classifying a full-size wallpaper.
_PIXELS_PER_BATCH = 128 * 1024
_MAX_DECODED_BYTES = 512 << 20

FAMILIES = (
    "red",
    "orange",
    "yellow",
    "green",
    "teal",
    "blue",
    "purple",
    "pink",
    "brown",
    "black",
    "grey",
    "white",
)


@dataclass
class Palette:
    # The main colours as `#rrggbb`, the most of the picture first.
    colors: list[str] = field(default_factory=list)
    # The families the picture is mostly made of, the most first, then `dark`
    # or `light` for a picture that is mostly either.
    names: list[str] = field(default_factory=list)


def _families(red: np.ndarray, green: np.ndarray, blue: np.ndarray):
    """The family of each pixel, as an index into `FAMILIES`, and its lightness."""
    biggest = np.maximum(np.maximum(red, green), blue)
    smallest = np.minimum(np.minimum(red, green), blue)
    chroma = biggest - smallest
    light = (biggest + smallest) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        sector = np.where(
            (red >= green) & (red >= blue),
            # `rem_euclid(6.0)`: fmod, then made non-negative.
            np.where(
                np.fmod((green - blue) / chroma, 6.0) < 0,
                np.fmod((green - blue) / chroma, 6.0) + 6.0,
                np.fmod((green - blue) / chroma, 6.0),
            ),
            np.where(
                green >= blue,
                (blue - red) / chroma + 2.0,
                (red - green) / chroma + 4.0,
            ),
        )
        hue = 60.0 * sector
    colourful = np.select(
        [
            ~((hue >= 15.0) & (hue < 345.0)),
            hue < 45.0,
            hue < 70.0,
            hue < 165.0,
            hue < 195.0,
            hue < 255.0,
            hue < 290.0,
        ],
        [0, np.where(light < 0.4, 8, 1), 2, 3, 4, 5, 6],
        default=7,
    )
    neutral = np.where(light > 0.8, 11, np.where(light < 0.25, 9, 10))
    family = np.where(biggest < 0.15, 9, np.where(chroma < 0.12, neutral, colourful))
    return family, light


def _round(value: float) -> int:
    """Rust's `f64::round`: halves go away from zero."""
    whole = math.floor(value)
    return whole + (1 if value - whole >= 0.5 else 0)


def of(data: bytes) -> Palette:
    """The palette of the original image's first frame."""
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            if (
                image.width * image.height * max(len(image.getbands()), 4)
                > _MAX_DECODED_BYTES
            ):
                raise ValueError("image is too large to extract a palette")
            pixels = np.asarray(image.convert("RGB"), dtype=np.uint8).reshape(-1, 3)
    except (Image.DecompressionBombError, SyntaxError) as error:
        raise ValueError(f"could not decode the image: {error}") from error

    counts = np.zeros(len(FAMILIES), dtype=np.int64)
    sums = np.zeros((3, len(FAMILIES)))
    lightness = 0.0
    total = len(pixels)
    for start in range(0, total, _PIXELS_PER_BATCH):
        batch = pixels[start : start + _PIXELS_PER_BATCH]
        red, green, blue = (batch[:, i].astype(np.float64) / 255.0 for i in range(3))
        family, light = _families(red, green, blue)
        counts += np.bincount(family, minlength=len(FAMILIES))
        for i in range(3):
            sums[i] += np.bincount(family, weights=batch[:, i], minlength=len(FAMILIES))
        lightness += float(light.sum())

    def share(f: int) -> float:
        return int(counts[f]) / total

    order = [int(f) for f in np.argsort(-counts, kind="stable") if counts[f] > 0]
    colors = []
    for f in [f for f in order if share(f) >= SWATCH][:SWATCHES]:
        r, g, b = (min(_round(float(s[f]) / int(counts[f])), 255) for s in sums)
        colors.append(f"#{r:02x}{g:02x}{b:02x}")
    names = [FAMILIES[f] for f in order if share(f) >= NAMED]
    mean = lightness / total
    if mean < 0.3:
        names.append("dark")
    elif mean > 0.7:
        names.append("light")
    return Palette(colors, names)
