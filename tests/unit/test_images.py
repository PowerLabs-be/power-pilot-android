"""Our images are there, and an official logo is recognized."""

import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zlib

import paths  # noqa: F401
import draw
import images

LOGO = "M1 1" + "L20.5 30.25" * 8 + "Z"
VECTOR = f'<vector><path android:pathData="{LOGO}" /><path android:pathData="M0 0H5" /></vector>'


def binary_xml(*texts: str, utf8: bool) -> bytes:
    """Return the start of a compiled XML file: a header and the strings."""
    body, offsets = b"", []
    for text in texts:
        offsets.append(len(body))
        data = text.encode("utf-8" if utf8 else "utf-16-le")
        if utf8:
            size = bytes([0x80 | len(data) >> 8, len(data) & 0xFF])
            body += size + size + data + b"\0"
        else:
            body += struct.pack("<H", len(text)) + data + b"\0\0"
    start = 28 + 4 * len(texts)
    pool = struct.pack(
        "<HHIIIIII", 1, 28, start + len(body), len(texts), 0, 0x100 * utf8, start, 0
    )
    return (
        b"\x03\0\x08\0\0\0\0\0" + pool + struct.pack(f"<{len(texts)}I", *offsets) + body
    )


def png(width: int, depth: int, kind: int, rows: bytes, **extra: bytes) -> bytes:
    """Return a PNG, with the compressed rows as they are."""

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + b"crc!"

    row = 1 + (width * depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kind] + 7) // 8
    header = struct.pack(">IIBBBBB", width, len(rows) // row, depth, kind, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + b"".join(chunk(name.encode(), data) for name, data in extra.items())
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class FingerprintTest(unittest.TestCase):
    """The same image in two forms has the same mark."""

    def test_vector(self) -> None:
        """A drawing is recognized in the source and in the app."""
        mark = images.fingerprints(VECTOR.encode())
        self.assertEqual(len(mark), 1, "short paths do not count")
        for utf8 in (True, False):
            with self.subTest(utf8=utf8):
                data = binary_xml("vector", LOGO, "é", utf8=utf8)
                self.assertEqual(images.fingerprints(data), mark)

    def test_png(self) -> None:
        """A PNG is recognized when the build writes it in another way."""
        red, blue, gone = b"\xff\0\0\xff", b"\0\0\xff\xff", b"\x12\x34\x56\0"
        expected = images.fingerprints(
            png(2, 8, 6, b"\0" + red + blue + b"\0" + gone + red)
        )
        for name, data in (
            # Each row as the difference with the pixel to the left, or above
            (
                "filters",
                png(
                    2, 8, 6, b"\1" + red + b"\1\0\xff\0" + b"\2\1\0\0\1" + b"\xff\0\1\0"
                ),
            ),
            (
                "colors in a list",
                png(
                    2,
                    2,
                    3,
                    b"\0\x10\0\x80",
                    PLTE=b"\xff\0\0\0\0\xff\0\0\0",
                    tRNS=b"\xff\xff\0",
                ),
            ),
        ):
            with self.subTest(name):
                self.assertEqual(images.fingerprints(data), expected)
        other = png(2, 8, 6, b"\0" + red + blue + b"\0" + red + red)
        self.assertNotEqual(images.fingerprints(other), expected)

    def test_our_png(self) -> None:
        """The reader gives back what draw.py wrote."""
        picture = draw.Picture(3, 2)
        picture.tile(0, 0, 3, 1, 0.01, "#04A695")
        width, height, pixels = images.png_pixels(picture.png())
        self.assertEqual((width, height), (3, 2))
        self.assertEqual(pixels[4:8], bytes([0x04, 0xA6, 0x95, 0xFF]))
        self.assertEqual(pixels[12:], bytes(12))


class OurImagesTest(unittest.TestCase):
    """The files in images/."""

    def test_up_to_date(self) -> None:
        """Somebody ran draw.py after the last change of the logo."""
        drawn = {
            name: images.fingerprints(
                data if isinstance(data, bytes) else data.encode()
            )
            for name, data in draw.images().items()
        }
        files = {
            name: images.fingerprints(data)
            for name, data in images.our_images().items()
        }
        self.assertEqual(files, drawn)

    def test_no_official_logo(self) -> None:
        """Ours are not in the list of official logos."""
        content = json.loads(images.FILE.read_text("utf-8"))
        for name, data in images.our_images().items():
            self.assertIn(name, content["seen"])
            self.assertFalse(images.fingerprints(data) & content["logos"].keys(), name)


class ApplyTest(unittest.TestCase):
    """A person looks at every new image."""

    def setUp(self) -> None:
        """Make an app with one logo, and our image for it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "app"
        self.logo = "app/src/main/res/drawable/logo.xml"
        ours = Path(folder.name) / "images"
        for root, content in ((self.root, VECTOR), (ours, "<vector/>")):
            file = root / self.logo
            file.parent.mkdir(parents=True)
            file.write_text(content, encoding="utf-8")
        for name, value in (
            ("OURS", ours),
            ("FILE", Path(folder.name) / "images.json"),
            ("REMOVED", ()),
        ):
            patch = mock.patch.object(images, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        images.save(self.root)

    def test_replace(self) -> None:
        """Our image comes in its place, and the logo is known."""
        images.apply(self.root)
        self.assertEqual((self.root / self.logo).read_text("utf-8"), "<vector/>")
        logos = json.loads(images.FILE.read_text("utf-8"))["logos"]
        self.assertEqual(list(logos.values()), ["logo.xml"])

    def test_stops(self) -> None:
        """A new, a changed and a missing image."""
        logo = self.root / self.logo
        new = logo.with_name("new.png")
        for message, change in (
            ("new image: .*new.png", lambda: new.write_bytes(b"x")),
            ("changed image: .*logo.xml", lambda: logo.write_text("<vector></vector>")),
            ("no longer in the app: .*logo.xml", logo.unlink),
        ):
            change()
            with (
                self.subTest(message),
                self.assertRaisesRegex(images.ImageError, message),
            ):
                images.apply(self.root)


if __name__ == "__main__":
    unittest.main()
