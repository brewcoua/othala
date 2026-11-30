"""Wallpaper thumbnails (docs/cli.md#thumbnails), as the Rust `thumbs.rs` makes them.

The catalogue's colours are worked out from the thumbnail, so the pixels have
to match Rust's: the source is decoded upright, cropped to 16:9 around the
centre, and averaged down to 480x270 with the `image` crate's integer
`thumbnail` (every source pixel feeds one output pixel, the window edges worked
out in f32). Pillow only decodes and encodes; the averaging is numpy. The PNG
bytes can differ from Rust's (another deflate), the pixels do not.
"""

import io

import numpy as np
from PIL import Image, ImageOps

from ._theme_files import ThemeError
from ._txn_fs import Loc

WIDTH = 480
HEIGHT = 270
# Larger sources are not thumbnailed: nothing in the manifest comes close.
MAX_SOURCE = 256 << 20
# `image`'s default `Limits::max_alloc`: a decode needing more fails.
MAX_ALLOC = 512 << 20
# The formats the Rust build enables: png, jpeg, webp, gif.
_FORMATS = ["PNG", "JPEG", "WEBP", "GIF"]

# The allocation limit above is the one that applies.
Image.MAX_IMAGE_PIXELS = None


def loc(wallpaper: str) -> Loc:
    return Loc("cache", f"thumbs/{wallpaper}.png")


def decode(data: bytes) -> np.ndarray:
    """The first frame, turned upright, as rows x columns x channels of u8."""
    try:
        image = Image.open(io.BytesIO(data), formats=_FORMATS)
        if image.width * image.height * len(image.getbands()) > MAX_ALLOC:
            raise ThemeError("the image needs more memory than a decode may use")
        image.load()
        container = image.format
        image = ImageOps.exif_transpose(image)
    except (OSError, ValueError, SyntaxError) as error:
        raise ThemeError(f"could not decode the image: {error}") from error
    if container == "GIF":
        image = image.convert("RGBA")
    elif image.mode == "P" or "transparency" in image.info:
        # A palette, or a colour key, becomes the alpha channel Rust expands it to.
        keyed = "transparency" in image.info
        image = image.convert("LA" if image.mode == "L" else "RGBA" if keyed else "RGB")
    elif image.mode not in ("L", "LA", "RGB", "RGBA"):
        # 1-bit, 16-bit and the rest: Rust keeps 16 bits, this keeps 8.
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    array = np.asarray(image)
    return array.reshape(*array.shape[:2], -1)


def _fract(x: np.float32) -> np.float32:
    return np.float32(x - np.trunc(x))


def _edges(source: int, target: int):
    """Each output's window along one axis: `[low, high)` and the f32 edges it came from."""
    ratio = np.float32(source) / np.float32(target)
    low_f = np.arange(target, dtype=np.float32) * ratio
    high_f = low_f + ratio
    low = np.clip(np.ceil(low_f), 0, source - 1).astype(np.int64)
    high = np.minimum(np.maximum(np.ceil(high_f).astype(np.int64), low), source)
    return low_f, high_f, low, high


def thumbnail(image: np.ndarray, new_width: int, new_height: int) -> np.ndarray:
    """`image::imageops::thumbnail`, exactly, for 8-bit channels."""
    height, width, channels = image.shape
    out = np.zeros((new_height, new_width, channels), dtype=np.uint8)
    if height == 0 or width == 0:
        return out
    bottom_f, top_f, bottom, top = _edges(height, new_height)
    left_f, right_f, left, right = _edges(width, new_width)
    wide = left != right
    for y in range(new_height):
        b, t = int(bottom[y]), int(top[y])
        blocks = wide if b != t else np.zeros(new_width, bool)
        if blocks.any():
            band = image[b:t].sum(axis=0, dtype=np.int64)
            columns = np.concatenate(
                [np.zeros((1, channels), np.int64), np.cumsum(band, axis=0)]
            )
            n = np.where(blocks, (right - left) * (t - b), 1)[:, None]
            # Rounded half up in integers, as the crate does.
            mean = (columns[right] - columns[left] + n // 2) // n
            out[y, blocks] = np.minimum(mean[blocks], 255)
        for x in np.flatnonzero(~blocks):
            edges = (bottom_f[y], top_f[y], left_f[x], right_f[x])
            out[y, x] = _edge_pixel(image, b, t, int(left[x]), int(right[x]), edges)
    return out


def _edge_pixel(image, bottom, top, left, right, edges) -> np.ndarray:
    """A window with no whole source pixel along one axis or both: blend the neighbours."""
    bottom_f, top_f, left_f, right_f = edges
    f32 = np.float32
    one, two = f32(1), f32(2)
    if bottom != top:
        fract = (_fract(left_f) + _fract(right_f)) / two
        rows = f32(top - bottom)
        low = image[bottom:top, right - 1].sum(axis=0, dtype=np.int64)
        high = image[bottom:top, right].sum(axis=0, dtype=np.int64)
        return _blend((one - fract) / rows, low, fract / rows, high)
    if left != right:
        fract = (_fract(top_f) + _fract(bottom_f)) / two
        columns = f32(right - left)
        low = image[top - 1, left:right].sum(axis=0, dtype=np.int64)
        high = image[top, left:right].sum(axis=0, dtype=np.int64)
        return _blend((one - fract) / columns, low, fract / columns, high)
    across = (_fract(top_f) + _fract(bottom_f)) / two
    along = (_fract(left_f) + _fract(right_f)) / two
    column, row = right - 1, top - 1
    bl, tl = image[row, column], image[row + 1, column]
    br, tr = image[row, column + 1], image[row + 1, column + 1]
    mixed = (
        (one - across) * along * br.astype(f32)
        + across * along * tr.astype(f32)
        + (one - across) * (one - along) * bl.astype(f32)
        + across * (one - along) * tl.astype(f32)
    )
    return mixed.astype(np.uint8)


def _blend(near, low, far, high) -> np.ndarray:
    return (near * low.astype(np.float32) + far * high.astype(np.float32)).astype(
        np.uint8
    )


def render(data: bytes) -> bytes:
    """Decode, cover 480x270 from the centre, and encode as PNG."""
    image = decode(data)
    height, width = image.shape[:2]
    # Crop to the target's aspect ratio around the centre, then scale down.
    if width * HEIGHT > height * WIDTH:
        crop_w, crop_h = height * WIDTH // HEIGHT, height
    else:
        crop_w, crop_h = width, width * HEIGHT // WIDTH
    crop_w, crop_h = max(crop_w, 1), max(crop_h, 1)
    top, left = (height - crop_h) // 2, (width - crop_w) // 2
    small = thumbnail(image[top : top + crop_h, left : left + crop_w], WIDTH, HEIGHT)
    out = io.BytesIO()
    Image.fromarray(small.squeeze(axis=2) if small.shape[2] == 1 else small).save(
        out, "PNG"
    )
    return out.getvalue()
