"""Draw our logo in every place where the app shows the one of Home Assistant.

Also the pictures with its blue, because transform/colors.py only changes text.
Run it again after changing the logo: python3 images/draw.py
It writes the files next to this script, under the same path as in the app, and
needs only the standard library. Android draws the .xml files itself. The .png
files are for old phones, a television and the list of widgets.
"""

import math
from pathlib import Path
import struct
import zlib

HERE = Path(__file__).parent
RES = "app/src/main/res"
COMMON = "common/src/main/res"

TEAL = "#04A695"
BUTTON = "#00A090"  # The same as in transform/colors.py
PURPLE = "#8F57E4"
GRAY = "#9AA0A6"
ORANGE = "#F29100"
WHITE = "#FFFFFF"
BLACK = "#000000"
# Instead of a text in a picture, so nothing needs a translation
BAR = "#C4C9CE"

# The two shapes of logo.svg, in a square of 512
SIZE = 512
TEAL_PATH = (
    "M40 88A48 48 0 0 1 88 40L358.24 40A117.12 117.12 0 0 1 475.36 157.12"
    "A117.12 117.12 0 0 1 358.24 274.24L328 274.24L328 181.12L355.36 181.12"
    "A24 24 0 0 0 379.36 157.12A24 24 0 0 0 355.36 133.12L136 133.12L136 472L40 472Z"
)
PURPLE_PATH = (
    "M184 181.12L280 181.12L280 354.88A24 24 0 0 0 304 378.88L472 378.88"
    "L472 472L304 472A120 120 0 0 1 184 352Z"
)
CENTER = ((40 + 475.36) / 2, (40 + 472) / 2)
# A round sign with a "!", next to the logo on the error screens
SIGN = "M424 16A72 72 0 0 1 424 160A72 72 0 0 1 424 16Z"
MARK = "M416 48H432V100H416ZM416 112H432V128H416Z"


def number(value):
    """Write a number without a tail of zeros."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def vector(dp, parts, canvas=SIZE, scale=1.0, move=(0.0, 0.0)):
    """Return an Android drawing. `parts` are (color, path), or only a path."""
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<!-- Made by images/draw.py of Power Pilot -->",
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"',
        f'    android:width="{dp}dp"',
        f'    android:height="{dp}dp"',
        f'    android:viewportWidth="{number(canvas)}"',
        f'    android:viewportHeight="{number(canvas)}">',
    ]
    for color, path in parts:
        on_logo = path in (TEAL_PATH, PURPLE_PATH) and (scale != 1 or any(move))
        if on_logo:
            lines += [
                "    <group",
                f'        android:scaleX="{number(scale)}"',
                f'        android:scaleY="{number(scale)}"',
                f'        android:translateX="{number(move[0])}"',
                f'        android:translateY="{number(move[1])}">',
            ]
        lines += [
            "    <path",
            f'        android:fillColor="{color}"',
            f'        android:pathData="{path}" />',
        ]
        if on_logo:
            lines.append("    </group>")
    return "\n".join([*lines, "</vector>", ""])


def logo(teal=TEAL, purple=PURPLE):
    """Return the parts of the logo."""
    return [(teal, TEAL_PATH), (purple, PURPLE_PATH)]


def centered(dp, share, teal=TEAL, purple=PURPLE):
    """Return a drawing with the logo in the middle, `share` of the width."""
    canvas = SIZE / share
    move = (canvas / 2 - CENTER[0], canvas / 2 - CENTER[1])
    return vector(dp, logo(teal, purple), canvas, move=move)


def error(parts):
    """Return the logo with a sign next to it."""
    sign = [(ORANGE, SIGN), (WHITE, MARK)]
    return vector(120, parts + sign, scale=0.78, move=(0, 112))


def outline(path):
    """Return the shapes of a path as points, with the curves in small steps."""
    words = path.replace(",", " ")
    for letter in "MLAHVZ":
        words = words.replace(letter, f" {letter} ")
    words = words.split()
    shapes = []
    x = y = 0.0
    while words:
        command = words.pop(0)
        if command == "Z":
            continue
        while words and words[0] not in "MLAHVZ":
            if command == "A":
                radius, _, _, large, sweep = (float(words.pop(0)) for _ in range(5))
                end = float(words.pop(0)), float(words.pop(0))
                shapes[-1] += arc((x, y), end, radius, large, sweep)
                x, y = end
                continue
            if command != "V":
                x = float(words.pop(0))
            if command != "H":
                y = float(words.pop(0))
            if command == "M":
                shapes.append([])
            shapes[-1].append((x, y))
    return shapes


def arc(start, end, radius, large, sweep):
    """Return points on a part of a circle, as in the SVG specification."""
    half_x, half_y = (start[0] - end[0]) / 2, (start[1] - end[1]) / 2
    half = math.hypot(half_x, half_y)
    height = math.sqrt(max(0.0, radius**2 - half**2)) / half
    side = 1 if large != sweep else -1
    middle_x = (start[0] + end[0]) / 2 + side * height * half_y
    middle_y = (start[1] + end[1]) / 2 - side * height * half_x
    first = math.atan2(start[1] - middle_y, start[0] - middle_x)
    turn = math.atan2(end[1] - middle_y, end[0] - middle_x) - first
    if sweep and turn < 0:
        turn += 2 * math.pi
    elif not sweep and turn > 0:
        turn -= 2 * math.pi
    steps = 24
    return [
        (
            middle_x + radius * math.cos(first + turn * step / steps),
            middle_y + radius * math.sin(first + turn * step / steps),
        )
        for step in range(1, steps + 1)
    ]


class Picture:
    """A small image with transparency."""

    def __init__(self, width, height):
        """Start empty."""
        self.width = width
        self.height = height
        self.pixels = [[(0.0, 0.0, 0.0, 0.0)] * width for _ in range(height)]

    def fill(self, shape, color):
        """Fill one shape, with soft edges: 8 lines in every row of pixels."""
        rgb = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
        lines = 8
        sides = list(zip(shape, shape[1:] + shape[:1]))
        for y in range(self.height):
            shares = {}
            for line in range(lines):
                at = y + (line + 0.5) / lines
                crossings = sorted(
                    x0 + (at - y0) * (x1 - x0) / (y1 - y0)
                    for (x0, y0), (x1, y1) in sides
                    if (y0 <= at) != (y1 <= at)
                )
                for left, right in zip(crossings[::2], crossings[1::2]):
                    for x in range(max(0, int(left)), min(self.width, int(right) + 1)):
                        share = min(x + 1, right) - max(x, left)
                        shares[x] = shares.get(x, 0.0) + max(0.0, share) / lines
            for x, share in shares.items():
                self._blend(x, y, rgb, min(1.0, share))

    def _blend(self, x, y, rgb, alpha):
        """Put a color over one pixel."""
        *old, below = self.pixels[y][x]
        total = alpha + below * (1 - alpha)
        if total:
            mixed = [
                (new * alpha + color * below * (1 - alpha)) / total
                for new, color in zip(rgb, old)
            ]
            self.pixels[y][x] = (*mixed, total)

    def tile(self, left, top, width, height, radius, color):
        """Fill a rectangle with round corners."""
        right, bottom = left + width, top + height
        turn = f"A{radius} {radius} 0 0 1"
        (shape,) = outline(
            f"M{left + radius} {top}L{right - radius} {top}{turn} {right} {top + radius}"
            f"L{right} {bottom - radius}{turn} {right - radius} {bottom}"
            f"L{left + radius} {bottom}{turn} {left} {bottom - radius}"
            f"L{left} {top + radius}{turn} {left + radius} {top}Z"
        )
        self.fill(shape, color)

    def logo(self, middle_x, middle_y, height):
        """Draw the logo around a point."""
        scale = height / 432
        for color, path in logo():
            for shape in outline(path):
                moved = [
                    (
                        (x - CENTER[0]) * scale + middle_x,
                        (y - CENTER[1]) * scale + middle_y,
                    )
                    for x, y in shape
                ]
                self.fill(moved, color)

    def png(self):
        """Return the image as a PNG file."""
        rows = b"".join(
            b"\0"
            + bytes(
                round(value)
                for red, green, blue, alpha in row
                for value in (red, green, blue, alpha * 255)
            )
            for row in self.pixels
        )

        def chunk(kind, data):
            body = kind + data
            return (
                struct.pack(">I", len(data))
                + body
                + struct.pack(">I", zlib.crc32(body))
            )

        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, 9))
            + chunk(b"IEND", b"")
        )


def launcher(size, radius):
    """Return the icon for Android 7, which does not cut out a shape itself."""
    picture = Picture(size, size)
    picture.tile(0, 0, size, size, size * radius, WHITE)
    picture.logo(size / 2, size / 2, size * 0.56)
    return picture.png()


def banner():
    """Return the image on a television. It shows the name next to it."""
    picture = Picture(320, 180)
    picture.tile(0, 0, 320, 180, 0.01, WHITE)
    picture.logo(160, 90, 104)
    return picture.png()


def media_player():
    """Return the example in the list of widgets, without any text."""
    picture = Picture(300, 88)
    picture.tile(0, 0, 300, 88, 12, WHITE)
    picture.logo(44, 44, 52)
    picture.tile(140, 32, 106, 12, 6, BAR)
    for left, glyph in (
        (98, "M0 0H2V12H0ZM12 0V12L2 6Z"),
        (135, "M10 0V12L0 6ZM20 0V12L10 6Z"),
        (188, "M0 0L10 6L0 12Z"),
        (234, "M0 0L10 6L0 12ZM10 0L20 6L10 12Z"),
        (276, "M0 0L10 6L0 12ZM10 0H12V12H10Z"),
    ):
        for shape in outline(glyph):
            picture.fill([(x + left, y + 68) for x, y in shape], BLACK)
    return picture.png()


def todo():
    """Return the example of a list of tasks, with our color and without any text."""
    picture = Picture(670, 857)
    picture.tile(0, 0, 670, 857, 0.01, WHITE)
    picture.tile(44, 86, 292, 24, 12, BAR)
    picture.tile(510, 32, 128, 128, 42, BUTTON)
    for top, width, box in ((201, 150, BLACK), (329, 210, BLACK), (458, 120, BUTTON)):
        picture.tile(44, top, 48, 48, 5, box)
        if box == BLACK:
            picture.tile(49, top + 5, 38, 38, 0.01, WHITE)
        picture.tile(112, top + 16, width, 16, 8, BAR)
    # Made for a square of 24, and 64 wide here: add, load again and done
    for color, left, top, glyph in (
        (WHITE, 542, 64, "M5 11H11V5H13V11H19V13H13V19H11V13H5Z"),
        (
            BUTTON,
            413,
            64,
            "M17.65 6.35A8 8 0 1 0 19.73 14L17.65 14A6 6 0 1 1 16.22 7.78L13 11H20V4Z",
        ),
        (WHITE, 36, 450, "M10 17L5 12L6.41 10.59L10 14.17L17.59 6.58L19 8Z"),
    ):
        for shape in outline(glyph):
            moved = [(x * 64 / 24 + left, y * 64 / 24 + top) for x, y in shape]
            picture.fill(moved, color)
    return picture.png()


def images():
    """Return all files, by their path in the app."""
    # The icon is 108 wide. Phones show 72 of it or less, in a shape of their own.
    icon = centered(108, 0.5)
    one_color = centered(108, 0.5, WHITE, WHITE)
    files = {
        f"{RES}/drawable/ic_launcher_foreground.xml": icon,
        f"{RES}/drawable/ic_launcher_foreground_round.xml": icon,
        f"{RES}/drawable/ic_launcher_monochrome.xml": one_color,
        f"{RES}/drawable/ic_launcher_monochrome_round.xml": one_color,
        # Android draws the second one while the app starts, and the app the first.
        # Both are 112 wide on the screen, so the logo does not jump.
        f"{RES}/drawable/app_icon_launch.xml": vector(120, logo()),
        f"{RES}/drawable-v31/app_icon_launch_screen.xml": centered(288, 112 / 288),
        f"{RES}/drawable/ic_home_assistant_branding.xml": vector(240, logo()),
        f"{RES}/drawable/ic_casita_crying.xml": error(logo()),
        f"{RES}/drawable/ic_casita_no_connection.xml": error(logo(GRAY, GRAY)),
        f"{RES}/drawable/ic_casita_problem.xml": error(logo()),
        f"{RES}/drawable-nodpi/widget_example_media_player_controls.png": media_player(),
        f"{RES}/drawable-nodpi/widget_example_todo.png": todo(),
        f"{RES}/mipmap-xhdpi/ic_banner.png": banner(),
        f"{COMMON}/drawable/ic_casita.xml": vector(32, logo(BLACK, BLACK)),
        # Android uses only the shape in a notification
        f"{COMMON}/drawable/ic_stat_ic_notification.xml": vector(
            24, logo(WHITE, WHITE)
        ),
        f"{COMMON}/drawable/ic_stat_ic_notification_blue.xml": vector(24, logo()),
    }
    for density, size in (
        ("mdpi", 48),
        ("hdpi", 72),
        ("xhdpi", 96),
        ("xxhdpi", 144),
        ("xxxhdpi", 192),
    ):
        files[f"{RES}/mipmap-{density}/ic_launcher.png"] = launcher(size, 0.2)
        files[f"{RES}/mipmap-{density}/ic_launcher_round.png"] = launcher(size, 0.5)
    return files


def main():
    """Write all images."""
    for name, data in images().items():
        file = HERE / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data if isinstance(data, bytes) else data.encode())


if __name__ == "__main__":
    main()
