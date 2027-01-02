"""The name, the id and the version come from pins.json only."""

import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from paths import ROOT
import pins


def read(**changes) -> dict:
    """Return the values for a pins.json with some changes."""
    content = json.loads(pins.FILE.read_text("utf-8")) | changes
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "pins.json"
        file.write_text(json.dumps(content), encoding="utf-8")
        return pins.read(file)


class PinsTest(unittest.TestCase):
    """Test pins.py."""

    def test_version(self) -> None:
        """A rebuild shows in the version, and Android sees it as newer."""
        first = read(upstream="2026.12.3", upstream_version_code=26808, rebuild=1)
        self.assertEqual(first["version"], "2026.12.3-pp1")
        self.assertEqual(first["version_code"], 2680810)
        last = read(upstream_version_code=26808, rebuild=9)
        following = read(upstream_version_code=26809, rebuild=1)
        self.assertLess(last["version_code"], following["version_code"])

    def test_rebuild_has_one_digit(self) -> None:
        """A tenth rebuild would have the version code of the next release."""
        for rebuild in (0, 10):
            with self.subTest(rebuild), self.assertRaises(SystemExit):
                read(rebuild=rebuild)

    def test_test_app_and_real_app(self) -> None:
        """The suffixes make the difference, the name in the texts is the same."""
        test = read(test_id_suffix=".beta", test_name_suffix=" Beta")
        real = read(test_id_suffix="", test_name_suffix="")
        self.assertEqual(test["application_id"], real["application_id"] + ".beta")
        self.assertEqual(test["app_name"], real["app_name"] + " Beta")
        self.assertEqual(test["name"], real["name"])

    def test_push(self) -> None:
        """An address that can not exist is a placeholder. It takes both addresses."""
        none = "https://push.invalid/x"
        real = "https://push.example.com/x"
        self.assertFalse(read(push_url=none, rate_limit_url=none)["push"])
        self.assertTrue(read(push_url=real, rate_limit_url=real)["push"])
        for push, limit in ((none, real), (real, none)):
            with (
                self.subTest(push),
                self.assertRaisesRegex(SystemExit, "push_url and rate_limit_url"),
            ):
                read(push_url=push, rate_limit_url=limit)

    def test_github(self) -> None:
        """Every value is one line, as GitHub wants it."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            pins.main("github")
        lines = output.getvalue().splitlines()
        self.assertEqual(
            dict(line.split("=", 1) for line in lines).keys(), pins.read().keys()
        )

    def test_unknown_field(self) -> None:
        """A typing error in a workflow does not give an empty value."""
        with self.assertRaises(SystemExit):
            pins.main("aplication_id")

    def test_pins(self) -> None:
        """The pins are exact, and nothing goes to an official server."""
        pinned = json.loads(pins.FILE.read_text("utf-8"))
        self.assertRegex(pinned["commit"], r"^[0-9a-f]{40}$")
        self.assertRegex(pinned["upstream"], r"^\d+\.\d+\.\d+$")
        for name, value in pinned["sha256"].items():
            self.assertRegex(value, r"^[0-9a-f]{64}$", name)
        for name in ("site_url", "push_url", "rate_limit_url"):
            self.assertTrue(pinned[name].startswith("https://"), name)
            self.assertNotIn("home-assistant", pinned[name])
        self.assertRegex(pins.read()["application_id"], r"^[a-z]\w*(\.[a-z]\w*)+$")

    def test_name_is_in_no_other_place(self) -> None:
        """The scripts take the name, the id and the addresses from pins.json."""
        values = pins.read()
        for file in sorted((ROOT / "transform").glob("*.py")):
            code = re.sub(r'""".*?"""|#[^\n]*', "", file.read_text("utf-8"), flags=re.S)
            for name in ("application_id", "site_url", "push_url"):
                self.assertNotIn(values[name], code, file.name)
            if file.name not in ("apply.py", "texts.py"):
                self.assertNotIn(values["name"], code, file.name)


if __name__ == "__main__":
    unittest.main()
