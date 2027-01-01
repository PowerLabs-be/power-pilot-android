"""The blue of Home Assistant becomes the teal of our logo."""

from pathlib import Path
import tempfile
import unittest

import paths  # noqa: F401
import apply
import colors
import draw
import pins

PALETTE = f"{apply.COMMON}/common/compose/theme/HAColors.kt"
THEME = f"{apply.APP}/util/compose/Theme.kt"
NIGHT = "common/src/main/res/values-night/colors.xml"


def brightness(color: str) -> float:
    """Return how bright a color looks, from 0 to 1, as in the rules for contrast."""
    parts = [int(color[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


class ColorTest(unittest.TestCase):
    """Test the edits on files with only the colors in them."""

    def setUp(self) -> None:
        """Write every blue as often as the official files have it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = apply.Tree(Path(folder.name))
        for file, counts in colors.FILES.items():
            self.write(file, *(old for old in counts for _ in range(counts[old])))

    def write(self, file: str, *values: str) -> None:
        """Write a file with colors."""
        path = self.tree.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"#FF{value}\n" for value in values), encoding="utf-8")

    def test_replace(self) -> None:
        """No blue is left in any file."""
        apply.set_colors(self.tree)
        self.tree.check()
        for file, counts in colors.FILES.items():
            expected = [
                f"#FF{colors.TEAL_FOR[old]}"
                for old in counts
                for _ in range(counts[old])
            ]
            text = (self.tree.root / file).read_text("utf-8")
            self.assertEqual(text.splitlines(), expected, file)

    def test_stops(self) -> None:
        """A blue that changed, and one that is there more often than we know."""
        self.write(THEME, "03A9F4", "0288D2")
        self.write(NIGHT, "192d36", "192d36")
        apply.set_colors(self.tree)
        self.assertEqual(
            self.tree.errors,
            [
                f"{THEME}: expected 1x, found 0x:\n0288D1",
                f"{NIGHT}: expected 1x, found 2x:\n192d36",
            ],
        )

    def test_logo(self) -> None:
        """Around our logo is its exact teal, also where the blue is the same one."""
        line = "    val {} = Color(0xFF18BCF2)\n"
        file = self.tree.root / PALETTE
        others = file.read_text("utf-8").replace("#FF18BCF2\n", "")
        file.write_text(line.format("Primary50") + line.format("Blue") + others)
        dots = "app/src/main/res/drawable/dots.xml"
        self.write(dots, "18BCF2", "18BCF2")
        apply.set_brand(self.tree, pins.read())
        apply.set_colors(self.tree)
        text = file.read_text("utf-8")
        self.assertIn("val Primary50 = Color(0xFF00C4B0)\n", text)
        self.assertIn("val Blue = Color(0xFF04A695)\n", text)
        text = (self.tree.root / dots).read_text("utf-8")
        self.assertEqual(text, "#FF04A695\n" * 2)

    def test_table(self) -> None:
        """Each blue is in a file, and its teal is as bright. This finds typing errors."""
        used = {old for counts in colors.FILES.values() for old in counts}
        self.assertEqual(used, colors.TEAL_FOR.keys())
        for old, new in colors.TEAL_FOR.items():
            with self.subTest(old):
                self.assertRegex(new, r"^[0-9a-fA-F]{6}$")
                self.assertGreater(new[2:4], new[4:], "more green than blue")
                if old == "03A9F4":  # Gets the teal of the newer buttons
                    self.assertEqual(new, colors.TEAL_FOR["009AC7"])
                else:
                    self.assertAlmostEqual(
                        brightness(new), brightness(old), delta=0.003
                    )

    def test_picture(self) -> None:
        """The buttons in the example of a widget look like the ones in the app."""
        self.assertEqual(draw.BUTTON, "#" + colors.TEAL_FOR["03A9F4"])


if __name__ == "__main__":
    unittest.main()
