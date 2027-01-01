"""Only files that a person has pinned end up in the source."""

from pathlib import Path
import tempfile
import unittest
import zipfile

import paths  # noqa: F401
import fetch

RES = "common/src/main/res"


class FetchTest(unittest.TestCase):
    """Test fetch.py, without the network."""

    def setUp(self) -> None:
        """Make a folder."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def archive(self, *names: str) -> Path:
        """Make a zip file with some files."""
        file = self.root / "strings.zip"
        with zipfile.ZipFile(file, "w") as target:
            for name in names:
                target.writestr(name, "<resources/>")
        return file

    def test_verify(self) -> None:
        """Another file than the pinned one stops everything."""
        sha = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        self.assertEqual(fetch.verify("x", b"hello", sha), b"hello")
        with self.assertRaisesRegex(SystemExit, "x: SHA-256 is"):
            fetch.verify("x", b"hello!", sha)

    def test_unpack(self) -> None:
        """Every language has its place, English stays the one of the source."""
        names = [
            f"{RES}/values{x}/strings.xml" for x in ("", "-nl", "-pt-rBR", "-b+sr+Latn")
        ]
        self.assertEqual(fetch.unpack(self.archive(*names), self.root), 3)
        self.assertTrue((self.root / names[1]).is_file())
        self.assertFalse((self.root / names[0]).exists())

    def test_unpack_something_else(self) -> None:
        """A path that does not belong there is refused."""
        for name in (
            "../x/strings.xml",
            f"{RES}/values-nl/other.xml",
            "app/build.gradle.kts",
        ):
            with self.subTest(name), self.assertRaisesRegex(SystemExit, "unexpected"):
                fetch.unpack(self.archive(name), self.root)


if __name__ == "__main__":
    unittest.main()
