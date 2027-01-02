"""Our name is in the texts, without wrong grammar around it."""

from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import paths  # noqa: F401
import pins
import texts

NAME = "Power Pilot"
VALUES = pins.read() | {"name": NAME}


class RuleTest(unittest.TestCase):
    """The rule for one text."""

    def test_brand(self) -> None:
        """Every way in which the translations write the name."""
        for before, language, after in (
            ("Open the Home Assistant app", "en", "Open the Power Pilot app"),
            (
                r"Home\u00A0Assistant\nCompanion app",
                "en",
                r"Power\u00A0Pilot\nCompanion app",
            ),
            ("Home\u00a0Assistant", "fr", "Power\u00a0Pilot"),
            (r"uw Home \u00A0 Assistant", "nl", r"uw Power\u00A0Pilot"),
            ("Home-Assistant-Server", "de", "Power-Pilot-Server"),
            ("Home Assistant-server", "nl", "Power Pilot-server"),
            ("til home assistant", "no", "til Power Pilot"),
            ("HomeAssiastanti serveris", "et", "Power Piloti serveris"),
            # A name that is glued to an ending keeps it
            ("Home Assistantovi", "cs", "Power Pilotovi"),
            ("Home Assistentin", "fi", "Power Pilotin"),
            ("Home Assistantot", "hu", "Power Pilotot"),
            # These change with the sound of the name
            (r"Home Assistant\'ın", "tr", r"Power Pilot\'un"),
            (r"Home Assistant\'a", "tr", r"Power Pilot\'a"),
            ("Home Asistanına", "tr", r"Power Pilot\'a"),
            ("Home Asistanı", "tr", "Power Pilot"),
            ("Home Assistant를 시작", "ko-KR", "Power Pilot을 시작"),
            ("Home Assistant에서", "ko-KR", "Power Pilot에서"),
            # French and Catalan
            (r"l\'adresse d\'Home Assistant", "fr", r"l\'adresse de Power Pilot"),
            ("D’Home Assistant", "fr", "De Power Pilot"),
            # Not the name, but an address or an id
            (
                "http://homeassistant.local:8123",
                "en",
                "http://homeassistant.local:8123",
            ),
            ("https://www.home-assistant.io/", "en", "https://www.home-assistant.io/"),
            ("io.homeassistant.companion", "en", "io.homeassistant.companion"),
        ):
            with self.subTest(before):
                self.assertEqual(texts.brand(before, NAME, language), after)

    def test_other_name(self) -> None:
        """The company may still choose another name."""
        self.assertEqual(texts.brand(r"d\'Home Assistant", "Atlas", "fr"), r"d\'Atlas")
        self.assertEqual(texts.brand("Home Assistant-app", "Volt", "nl"), "Volt-app")

    def test_is_certain(self) -> None:
        """A text with a wrong word next to the name is not used."""
        for text, certain in (
            ("Verbonden met Power Pilot", True),
            (r"Power\u00A0Pilot", True),
            ("„Power Pilot“", True),
            (r"l\'Power Pilot", False),
            ("dell’Power Pilot", False),
            ("Power Pilot:lle", False),
            ("Power Pilot en HA", False),
            ("namų asistentas", False),
        ):
            with self.subTest(text):
                self.assertEqual(texts.is_certain(text, NAME), certain)

    def test_escape(self) -> None:
        """Our own texts are written the way Android wants them."""
        self.assertEqual(
            texts.escape('d\'un & "x" <b>\n'), r"d\'un &amp; \"x\" &lt;b>\n"
        )

    def test_language(self) -> None:
        """The name of a folder gives the language."""
        for folder, language in (
            ("values", "en"),
            ("values-nl", "nl"),
            ("values-pt-rBR", "pt-BR"),
            ("values-b+sr+Latn", "sr+Latn"),
            ("values-ro", "ro"),
        ):
            with self.subTest(folder):
                self.assertEqual(texts.language_of(folder), language)


class DecisionsTest(unittest.TestCase):
    """The decisions in texts.json."""

    def test_location(self) -> None:
        """Before Android asks, we say that the location is also used in the background.

        Google Play wants that, with these words.
        """
        for language, word in (
            ("en", "even when the app is closed or not in use"),
            ("nl", "ook als de app gesloten is of niet gebruikt wordt"),
            ("fr", "même lorsque l'application est fermée ou n'est pas utilisée"),
            ("de", "auch wenn die App geschlossen ist oder nicht verwendet wird"),
        ):
            with self.subTest(language):
                self.assertIn(word, texts.OWN["location_sharing_content"][language])

    def test_lists(self) -> None:
        """Every text is in one list, and our own texts fit."""
        own = texts.OWN.keys()
        self.assertFalse(
            own & texts.KEEP | own & texts.RENAME | texts.KEEP & texts.RENAME
        )
        self.assertEqual(len(texts.RENAME), len(texts.DECISIONS["rename"]))
        for key, languages in texts.OWN.items():
            with self.subTest(key):
                self.assertIn("en", languages)
                self.assertTrue(
                    len(languages) == 1 or languages.keys() >= texts.OUR_LANGUAGES
                )
                for text in languages.values():
                    text.format(**VALUES)
                    self.assertNotRegex(text, r"\bPower Pilot\b", "write {name}")


class ApplyTest(unittest.TestCase):
    """All languages of a small app."""

    def setUp(self) -> None:
        """Make the app, and decisions for it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, value in (
            ("OWN", {"about": {"en": "{name}, by 'us'", "nl": "{name}, van ons"}}),
            ("KEEP", {"old"}),
            ("RENAME", {"share"}),
        ):
            patch = mock.patch.object(texts, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.write(
            "",
            share="Share with Home Assistant",
            old="Home Assistant 1",
            ok="OK",
            about="x",
        )

    def write(self, language: str, file: str = "strings", **content: str) -> None:
        """Write the texts of one language."""
        folder = self.root / texts.RES / f"values{language}"
        folder.mkdir(parents=True, exist_ok=True)
        lines = [
            f'    <string name="{key}">{text}</string>\n'
            for key, text in content.items()
        ]
        (folder / f"{file}.xml").write_text(
            "<resources>\n" + "".join(lines) + "</resources>\n", encoding="utf-8"
        )

    def apply(self, language: str = "") -> dict:
        """Apply everything, return the texts of one language."""
        list(texts.apply(self.root, VALUES))
        return texts.read(self.root / texts.RES / f"values{language}/strings.xml")

    def test_english(self) -> None:
        """Renamed, kept and our own."""
        self.assertEqual(
            self.apply(),
            {
                "share": "Share with Power Pilot",
                "old": "Home Assistant 1",
                "ok": "OK",
                "about": r"Power Pilot, by \'us\'",
            },
        )

    def test_translation(self) -> None:
        """Our own text is added, and a text that is gone is removed."""
        self.write(
            "-nl", share="Delen met Home Assistant", old="Home Assistant 1", gone="x"
        )
        self.assertEqual(
            self.apply("-nl"),
            {
                "share": "Delen met Power Pilot",
                "old": "Home Assistant 1",
                "about": "Power Pilot, van ons",
            },
        )

    def test_own_text_is_there_once(self) -> None:
        """English has a second file, which must not get our texts too."""
        self.write("", "strings_changelog", news="New")
        self.apply()
        file = self.root / texts.RES / "values/strings_changelog.xml"
        self.assertEqual(texts.read(file), {"news": "New"})

    def test_uncertain_translation(self) -> None:
        """A translated name shows the English text instead."""
        self.write("-lt", share="Bendrinti su namų asistentu", about="x", ok="")
        self.assertEqual(self.apply("-lt"), {"ok": ""})

    def test_our_languages_stop(self) -> None:
        """Dutch, French and German never fall back to English unseen."""
        self.write("-fr", share=r"Partager avec l\'Home Assistant")
        with self.assertRaisesRegex(texts.TextError, "values-fr.*\n  share: Partager"):
            self.apply()

    def test_new_text_stops(self) -> None:
        """A person decides about every new text with the name."""
        for text in ("Ask Home Assistant", "Ask HA"):
            self.write("", share="Home Assistant", old="x", about="x", new=text)
            with (
                self.subTest(text),
                self.assertRaisesRegex(texts.TextError, "new: Ask"),
            ):
                self.apply()

    def test_decision_without_a_text(self) -> None:
        """A text that we wrote for nothing stops too."""
        self.write("", share="Home Assistant", old="x")
        with self.assertRaisesRegex(texts.TextError, "own or keep: about"):
            self.apply()

    def test_no_longer_needed(self) -> None:
        """A text that lost the name is only a note."""
        self.write("", share="Share", old="x", about="x")
        notes = list(texts.apply(self.root, VALUES))
        self.assertRegex(notes[0], "no longer needed .*: share")


class DocumentationTest(unittest.TestCase):
    """The name only has endings that we looked at."""

    def test_endings(self) -> None:
        """The name of pins.json is in the list, or the build says so."""
        for endings in texts.ENDINGS.values():
            for language, table in endings.items():
                self.assertRegex(language, r"^[a-z]{2}$")
                self.assertFalse([end for end in table if re.search(r"\s", end)])


if __name__ == "__main__":
    unittest.main()
