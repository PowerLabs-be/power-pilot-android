"""The edits stop when Home Assistant changes the text they need."""

from pathlib import Path
import tempfile
import unittest

import paths  # noqa: F401
import apply

MANIFEST = """<manifest>
    <uses-permission android:name="a.health.READ" />
    <uses-permission android:name="a.health.WRITE" />
    <activity android:name=".One" />

    <activity
        android:name=".Two">
        <intent-filter>
            <data android:host="x" />
        </intent-filter>

        <intent-filter android:autoVerify="true">
            <data android:host="y" />
        </intent-filter>
    </activity>
    <activity-alias
        android:name=".Alias"
        android:targetActivity=".Two" />
</manifest>
"""
SCREEN = """    Row {
        Button(
            icon = Icon(),
            onClick = {
                open(FORUM)
            },
        )
        Button(
            onClick = { open(HELP) },
        )
    }
"""


class TreeTest(unittest.TestCase):
    """Test the edits on a small tree."""

    def setUp(self) -> None:
        """Make the tree."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = apply.Tree(Path(folder.name))

    def edit(self, text: str, edit, *arguments) -> str:
        """Apply one edit to a text."""
        file = self.tree.root / "x"
        file.write_text(text, encoding="utf-8")
        edit("x", *arguments)
        return file.read_text("utf-8")

    def test_sub(self) -> None:
        """The number of matches must be exact."""
        self.assertEqual(
            self.edit("one two two", self.tree.sub, "one", "1"), "1 two two"
        )
        self.assertEqual(
            self.edit("one two two", self.tree.sub, "two", "2", 2), "one 2 2"
        )
        self.assertEqual(self.edit("one", self.tree.after, "one", " two"), "one two")
        self.tree.check()

    def test_every_error_is_shown(self) -> None:
        """Nothing is written for an edit that does not fit, and all are listed."""
        for old, count in (("three", 1), ("two", 1), ("one", 2)):
            with self.subTest(old):
                text = self.edit("one two two", self.tree.sub, old, "new", count)
                self.assertEqual(text, "one two two")
        self.tree.sub("gone", "a", "b")
        with self.assertRaises(apply.EditError) as caught:
            self.tree.check()
        for part in (
            "4 x",
            "x: expected 1x, found 2x:\ntwo",
            "gone: this file is gone",
        ):
            self.assertIn(part, str(caught.exception))

    def test_drop_lines(self) -> None:
        """Only the lines with the text go."""
        text = self.edit(MANIFEST, self.tree.drop_lines, "a.health.", 2)
        self.assertNotIn("uses-permission", text)
        self.assertEqual(len(text.splitlines()), len(MANIFEST.splitlines()) - 2)
        self.edit(MANIFEST, self.tree.drop_lines, "a.health.", 3)
        self.assertRegex(self.tree.errors[0], "expected 3x, found 2x")

    def test_drop_element(self) -> None:
        """An element goes with everything in it, and nothing else."""
        drop = self.tree.drop_element
        text = self.edit(MANIFEST, drop, "intent-filter", '"y"')
        self.assertIn('android:host="x"', text)
        self.assertNotIn("autoVerify", text)
        self.assertEqual(text.count("intent-filter"), 2)
        text = self.edit(MANIFEST, drop, "activity", '".Two"')
        self.assertIn('".One"', text)
        self.assertIn("<activity-alias", text)
        self.assertNotIn("intent-filter", text)
        text = self.edit(MANIFEST, drop, "activity", '".One"')
        self.assertIn('".Two">', text)
        text = self.edit(MANIFEST, drop, "activity-alias", '".Two"')
        self.assertIn('".Two">', text)
        self.assertNotIn("alias", text)
        self.tree.check()

    def test_drop_block(self) -> None:
        """One of two buttons goes."""
        text = self.edit(SCREEN, self.tree.drop_block, "Button", "FORUM")
        self.assertEqual(text, SCREEN[:10] + SCREEN[SCREEN.rindex("        Button") :])
        self.tree.check()
        self.edit(SCREEN, self.tree.drop_block, "Button", "CHAT")
        self.assertRegex(self.tree.errors[0], "found 0x:\nButton.* with CHAT")

    def test_overlay(self) -> None:
        """Every file of ours names the official version that it replaces."""
        files = {
            path.relative_to(apply.OVERLAY).as_posix()
            for path in apply.OVERLAY.rglob("*")
            if path.is_file() and path.name != ".DS_Store"
        }
        self.assertEqual(files, apply.REPLACED.keys())
        for file, sha in apply.REPLACED.items():
            self.assertRegex(sha, r"^[0-9a-f]{20}$", file)


if __name__ == "__main__":
    unittest.main()
