"""Replace the images with a logo of Home Assistant, and recognize those logos.

images.py <dir>          show the images that are new or changed, in an official tree
images.py --seen <dir>   a person has looked at them: write images.json again

images.json has every image of the official app that a person has looked at, so
a new logo can not slip in. Our own ones are in images/, draw.py makes them.
"""

from collections.abc import Iterator
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zlib

OURS = Path(__file__).parent.parent / "images"
FILE = Path(__file__).with_suffix(".json")
ROOTS = (
    "app/src/main",
    "app/src/minimal",
    "common/src/main",
    "microwakeword/src/main",
    "webrtc/src/main",
)
# The logo of the Open Home Foundation. Our LoadingScreen.kt does not use it, and
# when something else starts to, the build fails on the missing file.
REMOVED = (
    "common/src/main/res/drawable/ohf_lockup_inline_monochrome.xml",
    "common/src/main/res/drawable-night/ohf_lockup_inline_monochrome.xml",
)
_SUFFIXES = {".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg"}
# A shorter path is a dot or a line, many drawings have the same one
_MIN_PATH = 60


class ImageError(Exception):
    """An image needs a decision by a person."""


def find(root: Path) -> dict[str, bytes]:
    """Return all images of the parts of the app that we build."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for folder in ROOTS
        for path in sorted((root / folder).rglob("*"))
        if path.suffix in _SUFFIXES
        or (path.suffix == ".xml" and re.match("drawable|mipmap", path.parent.name))
    }


def digest(data: bytes) -> str:
    """Return a short hash, enough to recognize a file."""
    return hashlib.sha256(data).hexdigest()[:20]


def binary_xml_strings(data: bytes) -> Iterator[str]:
    """Yield the strings of a compiled XML file, as it is in an app."""
    kind, header, _, count, _, flags, start = struct.unpack_from("<HHIIIII", data, 8)
    if kind != 1:
        return
    for offset in struct.unpack_from(f"<{count}I", data, 8 + header):
        at = 8 + start + offset
        if flags & 0x100:  # UTF-8, with the length in characters and in bytes
            at += 2 if data[at] & 0x80 else 1
            size = data[at]
            at += 1
            if size & 0x80:
                size = (size & 0x7F) << 8 | data[at]
                at += 1
            yield data[at : at + size].decode("utf-8", "replace")
        else:
            (size,) = struct.unpack_from("<H", data, at)
            at += 2
            if size & 0x8000:
                size = (size & 0x7FFF) << 16 | struct.unpack_from("<H", data, at)[0]
                at += 2
            yield data[at : at + 2 * size].decode("utf-16-le", "replace")


def png_pixels(data: bytes) -> tuple[int, int, bytes]:
    """Return the size and the pixels of a PNG, however it is compressed.

    The Android build writes every PNG again, so the file itself changes.
    """
    width, height, depth, kind, _, _, interlaced = struct.unpack_from(
        ">IIBBBBB", data, 16
    )
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kind]
    if interlaced or depth > 8:
        raise ValueError("this kind of PNG is not supported")
    at, packed, palette, opacity = 8, b"", b"", b""
    while at < len(data):
        (size,) = struct.unpack_from(">I", data, at)
        name, body = data[at + 4 : at + 8], data[at + 8 : at + 8 + size]
        if name == b"IDAT":
            packed += body
        elif name == b"PLTE":
            palette = body
        elif name == b"tRNS":
            opacity = body
        at += 12 + size
    rows, row_size = zlib.decompress(packed), (width * channels * depth + 7) // 8
    step = max(1, channels * depth // 8)
    above, pixels = bytearray(row_size), bytearray()
    for y in range(height):
        start = y * (row_size + 1)
        method = rows[start]
        row = bytearray(rows[start + 1 : start + 1 + row_size])
        for x in range(row_size if method else 0):
            left = row[x - step] if x >= step else 0
            corner = above[x - step] if x >= step else 0
            guess = left + above[x] - corner
            row[x] = (
                row[x]
                + (
                    0,
                    left,
                    above[x],
                    (left + above[x]) // 2,
                    min((left, above[x], corner), key=lambda value: abs(guess - value)),
                )[method]
            ) & 0xFF
        above = row
        values = row
        if depth < 8:
            values = bytes(
                row[x * depth // 8] >> (8 - depth - x * depth % 8) & (1 << depth) - 1
                for x in range(width)
            )
        for x in range(0, width * channels, channels):
            value = values[x]
            if kind == 3:
                color = palette[3 * value : 3 * value + 3]
                alpha = opacity[value] if value < len(opacity) else 255
            elif kind in (0, 4):
                gray = value * 255 // ((1 << depth) - 1)
                color, alpha = bytes([gray] * 3), values[x + 1] if kind == 4 else 255
                if kind == 0 and opacity and value == opacity[1]:
                    alpha = 0
            else:
                color = bytes(values[x : x + 3])
                alpha = values[x + 3] if kind == 6 else 255
                if kind == 2 and opacity and color == opacity[1::2]:
                    alpha = 0
            # The color of an invisible pixel means nothing
            pixels += color + bytes([alpha]) if alpha else b"\0\0\0\0"
    return width, height, bytes(pixels)


def fingerprints(data: bytes) -> set[str]:
    """Return what recognizes an image, in the source and in the finished app."""
    if data.startswith(b"\x89PNG"):
        try:
            width, height, pixels = png_pixels(data)
        except ValueError:
            return {digest(data)}
        return {digest(f"{width}x{height}".encode() + pixels)}
    if data.startswith(b"\x03\0\x08\0"):
        texts = binary_xml_strings(data)
    elif data.lstrip().startswith(b"<"):
        texts = re.findall(r'pathData="([^"]+)"', data.decode("utf-8"))
    else:
        return {digest(data)}
    return {digest(text.encode()) for text in texts if len(text) >= _MIN_PATH}


def our_images() -> dict[str, bytes]:
    """Return our own images, by their path in the app."""
    return find(OURS)


def unseen(images: dict[str, bytes], seen: dict[str, str]) -> Iterator[str]:
    """Yield the images that no person has looked at yet."""
    for name, data in images.items():
        if name not in seen:
            yield f"new image: {name}"
        elif digest(data) != seen[name]:
            yield f"changed image: {name}"


def apply(root: Path) -> str:
    """Put our images over the official ones."""
    images = find(root)
    seen = json.loads(FILE.read_text("utf-8"))["seen"]
    wrong = list(unseen(images, seen))
    ours = our_images()
    wrong += [
        f"no longer in the app: {name}"
        for name in (*ours, *REMOVED)
        if name not in images
    ]
    if wrong:
        raise ImageError(
            "\n  ".join(wrong)
            + "\nLook at them. With a logo, the name or the blue: add ours "
            "to images/draw.py. Then: transform/images.py --seen <official tree>"
        )
    for name, data in ours.items():
        (root / name).write_bytes(data)
    for name in REMOVED:
        (root / name).unlink()
    return f"images: {len(ours)} replaced, {len(REMOVED)} removed"


def save(root: Path) -> None:
    """Write images.json for an official tree."""
    images = find(root)
    replaced = our_images().keys() | set(REMOVED)
    other = {
        mark
        for name, data in images.items()
        if name not in replaced
        for mark in fingerprints(data)
    }
    logos = {
        mark: Path(name).name
        for name, data in images.items()
        if name in replaced
        for mark in sorted(fingerprints(data) - other)
    }
    seen = {name: digest(data) for name, data in images.items()}
    FILE.write_text(
        json.dumps({"logos": logos, "seen": seen}, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--seen"] and len(sys.argv) == 3:
        save(Path(sys.argv[2]))
    elif len(sys.argv) == 2 and Path(sys.argv[1]).is_dir():
        known = json.loads(FILE.read_text("utf-8"))["seen"]
        print("\n".join(unseen(find(Path(sys.argv[1])), known)) or "nothing new")
    else:
        raise SystemExit(__doc__)
