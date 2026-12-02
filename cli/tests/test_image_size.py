"""The width and height in a wallpaper's file name come from its header."""

import unittest

from othala.txn.op import TxnError
from othala.txn.ops.assets import image_name

PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (640).to_bytes(4) + (360).to_bytes(4)
GIF = b"GIF89a" + (30).to_bytes(2, "little") + (20).to_bytes(2, "little")
# SOI, an APP0 segment to skip, a fill byte, then SOF0 (height before width).
JPEG = (
    b"\xff\xd8\xff\xe0\0\x04ab\xff\xff\xc0\0\x0b\x08"
    + (300).to_bytes(2)
    + (400).to_bytes(2)
)
RIFF = b"RIFF\0\0\0\0WEBP"
VP8 = (
    RIFF
    + b"VP8 \0\0\0\0\0\0\0\x9d\x01\x2a"
    + (50).to_bytes(2, "little")
    + (60).to_bytes(2, "little")
)
VP8L = RIFF + b"VP8L\0\0\0\0\x2f" + ((70 - 1) | (80 - 1) << 14).to_bytes(4, "little")
VP8X = (
    RIFF
    + b"VP8X\0\0\0\0\0\0\0\0"
    + (89).to_bytes(3, "little")
    + (99).to_bytes(3, "little")
)


class ImageNameTests(unittest.TestCase):
    def test_names_carry_the_size_of_each_format(self):
        for data, name in (
            (PNG, "640x360.png"),
            (GIF, "30x20.png"),
            (JPEG, "400x300.png"),
            (VP8, "50x60.png"),
            (VP8L, "70x80.png"),
            (VP8X, "90x100.png"),
        ):
            with self.subTest(name=name):
                self.assertEqual(image_name("w", data, "png"), name)

    def test_jpeg_progressive_and_extended_markers_count(self):
        for marker in (b"\xc1", b"\xc2"):
            data = JPEG.replace(b"\xff\xc0", b"\xff" + marker)
            self.assertEqual(image_name("w", data, "jpg"), "400x300.jpg")

    def test_unreadable_headers_are_refused(self):
        for data in (
            b"",
            b"<html>",
            PNG[:20],
            PNG[:16] + bytes(8),
            GIF[:8],
            JPEG[:12],
            b"\xff\xd8\xff\xda\0\x02",
            VP8[:25],
            RIFF + b"VP8X",
        ):
            with self.subTest(data=data), self.assertRaises(TxnError):
                image_name("w", data, "png")


if __name__ == "__main__":
    unittest.main()
