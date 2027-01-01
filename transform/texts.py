"""Put our name in the texts of the app, in every language.

texts.py <dir>    show what texts.json does not know yet, and change nothing

A person has decided about every English text with the old name, see texts.json:

  rename   gets our name
  keep     keeps the old name, with the reason
  own      a text of our own. Languages that are not listed show the English one

A translation that we can not change with certainty is left out, the app then
shows the English text. For Dutch, French and German the build stops instead.
"""

from collections.abc import Iterator
import json
from pathlib import Path
import re
import sys

RES = "common/src/main/res"
DECISIONS = json.loads(Path(__file__).with_suffix(".json").read_text("utf-8"))
OWN = DECISIONS["own"]
KEEP = {key for keys in DECISIONS["keep"].values() for key in keys}
RENAME = set(DECISIONS["rename"])
# Our customers read these, so no English in between
OUR_LANGUAGES = {"nl", "fr", "de"}

_TEXT = re.compile(
    r'(?P<start><string\b[^>]*?\bname="(?P<key>[^"]+)"[^>]*>)(?P<text>.*?)</string>',
    re.DOTALL,
)
# Translators make typing errors, and some translate the second word
_ASSISTANT = (
    "Assistant|assistant|Assistent|Assistend|Assistand|Assistan|Assistasnt"
    "|Assiastant|Asistant|Asistent|Asistan"
)
_SPACE = r"(?:[ \u00a0]|\\u00[aA]0)"
_GAP = rf"(?:{_SPACE}|-)"
# Small letters without a space are an address or an id. Group "end" is what a
# language glues to the name, such as "Home Assistantin" in Finnish.
_NAME = re.compile(
    rf"(?P<article>\b[dD]\\?['’])?(?:Home(?P<gap>{_GAP}*)|home(?P<gap2>{_SPACE}+))"
    rf"(?:{_ASSISTANT})(?P<end>(?:\\?['’])?[^\W\d_]*)"
)
_SHORT_NAME = re.compile(r"(?<![A-Za-z])HA(?![A-Za-z])")
# Two translations link to the official app where the English text has no link
_THEIR_LINK = re.compile(r"home-assistant\.io|io\.homeassistant")
# Endings that follow the last sounds of the name, so they fit one name only
ENDINGS = {
    "Power Pilot": {
        # The last vowel was a, now it is o
        "tr": {
            "ı": "",
            "ına": r"\'a",
            "ının": r"\'un",
            r"\'ı": r"\'u",
            r"\'ın": r"\'un",
            r"\'ınıza": r"\'unuza",
            r"\'dan": r"\'tan",
            r"\'ya": r"\'a",
        },
        # The name ended in a vowel, now in a consonant
        "ko": {"가": "이", "를": "을", "는": "은", "와": "과", "로": "으로"},
    }
}


class TextError(Exception):
    """A text needs a decision by a person."""


def has_name(text: str) -> bool:
    """Return if a text has the old name, also in its short form."""
    return bool(_NAME.search(text) or _SHORT_NAME.search(text))


def brand(text: str, name: str, language: str = "") -> str:
    """Write our name instead of the old one, but not yet for the short form."""
    endings = ENDINGS.get(name, {}).get(language.split("-")[0], {})

    def change(match: re.Match) -> str:
        gap = match["gap"] or match["gap2"] or " "
        gap = r"\u00A0" if "00" in gap else gap[0]
        # French has "d'Home Assistant", but "de Power Pilot"
        article = match["article"] or ""
        if article and name[0].lower() not in "aeiouh":
            article = f"{article[0]}e "
        end = endings.get(match["end"], match["end"])
        return article + name.replace(" ", gap) + end

    return _NAME.sub(change, text)


def name_pattern(name: str) -> str:
    """Return a pattern for our name, with any kind of space in it."""
    return rf"{_GAP}".join(map(re.escape, name.split(" ")))


def is_certain(text: str, name: str) -> bool:
    """Return if our name is in the text, and nothing around it looks wrong."""
    ours = name_pattern(name)
    return (
        re.search(ours, text) is not None
        and not has_name(text)
        # "l'Power Pilot" in French, "Power Pilot:lle" in Finnish
        and not re.search(rf"\w\\?['’]{ours}|{ours}:[a-z]", text)
    )


def escape(text: str) -> str:
    """Write a text the way Android wants it in an XML file."""
    for plain, escaped in (
        ("&", "&amp;"),
        ("<", "&lt;"),
        ("\n", r"\n"),
        ("'", r"\'"),
        ('"', r"\""),
    ):
        text = text.replace(plain, escaped)
    return text


def read(file: Path) -> dict[str, str]:
    """Return the texts of a file."""
    return {m["key"]: m["text"] for m in _TEXT.finditer(file.read_text("utf-8"))}


def language_of(folder: str) -> str:
    """Return the language of a folder: values-pt-rBR is pt-BR, values is en."""
    return re.sub(r"^values-?(b\+)?", "", folder).replace("-r", "-") or "en"


def own_text(key: str, language: str, values: dict) -> str:
    """Return our own text, or nothing when this language has none."""
    return escape(OWN[key].get(language, "").format(**values))


def problems(english: dict[str, str]) -> Iterator[str]:
    """Compare the English texts with the decisions."""
    for key, text in english.items():
        if has_name(text) and key not in OWN.keys() | KEEP | RENAME:
            yield f"new text, add it to rename, keep or own: {key}: {text}"
    for key in sorted(OWN.keys() | KEEP):
        if key not in english:
            yield f"this text is gone, remove it from own or keep: {key}"


def translate(language: str, key: str, text: str, name: str) -> str:
    """Return the text for a language, or nothing to show the English one."""
    if key in KEEP or not text:
        return text
    if _THEIR_LINK.search(text):
        return ""
    text = brand(text, name, language)
    if key not in RENAME:
        return text
    text = _SHORT_NAME.sub(name, text)
    return text if is_certain(text, name) else ""


def english_texts(root: Path) -> dict[str, str]:
    """Return the English texts. The changelog has a file of its own."""
    english = {}
    for file in sorted((root / RES / "values").glob("strings*.xml")):
        english.update(read(file))
    return english


def new_texts(
    language: str, before: dict[str, str], english: dict[str, str], values: dict
) -> dict[str, str]:
    """Return the texts of a file, without the ones that show English."""
    # A translation can have texts that the app no longer uses
    after = {
        key: translate(language, key, text, values["name"])
        for key, text in before.items()
        if key in english and key not in OWN
    }
    lost = [key for key, text in after.items() if before[key] and not text]
    if lost and language in OUR_LANGUAGES:
        raise TextError(
            f"values-{language}: write our own text in transform/texts.json for\n  "
            + "\n  ".join(f"{key}: {before[key]}" for key in lost)
        )
    for key in lost:
        del after[key]
    for key, languages in OWN.items():
        # English has two files, and the text belongs in the one that has it now
        if language in languages and (key in before or language != "en"):
            after[key] = own_text(key, language, values)
    return after


def write(file: Path, before: dict[str, str], after: dict[str, str]) -> None:
    """Change the texts in a file, and leave everything else as it is."""
    content = _TEXT.sub(
        lambda match: (
            f"{match['start']}{after[match['key']]}</string>"
            if match["key"] in after
            else ""
        ),
        file.read_text("utf-8"),
    )
    added = "".join(
        f'    <string name="{key}">{text}</string>\n'
        for key, text in after.items()
        if key not in before
    )
    file.write_text(
        content.replace("</resources>", added + "</resources>"), encoding="utf-8"
    )


def apply(root: Path, values: dict) -> Iterator[str]:
    """Change all languages, yield a summary."""
    english = english_texts(root)
    if wrong := list(problems(english)):
        raise TextError("transform/texts.json:\n  " + "\n  ".join(wrong))
    changed = left_out = old = files = 0
    for file in sorted((root / RES).glob("values*/strings*.xml")):
        before = read(file)
        after = new_texts(language_of(file.parent.name), before, english, values)
        if after != before:
            files += 1
            changed += sum(before.get(key) != text for key, text in after.items())
            gone = before.keys() - after.keys()
            left_out += len(gone & english.keys())
            old += len(gone - english.keys())
            write(file, before, after)
    if unused := sorted(key for key in RENAME if not has_name(english.get(key, ""))):
        yield f"note: no longer needed in transform/texts.json: {', '.join(unused)}"
    if values["name"] not in ENDINGS:
        yield f"note: look at ENDINGS in transform/texts.py for {values['name']}"
    yield (
        f"texts: {changed} changed in {files} files, {left_out} now show English, "
        f"{old} translations of texts that are gone removed"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for line in problems(english_texts(Path(sys.argv[1]))):
        print(line)
