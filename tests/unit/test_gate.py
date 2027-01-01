"""The gate finds what the edits do not know."""

import contextlib
import io
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
from unittest import mock
import zipfile

import paths  # noqa: F401
import apk
import gate
import images
import pins
import texts

VALUES = pins.read()
NAME = VALUES["name"]
APP_ID = VALUES["application_id"]


def badging(**changes: str) -> str:
    """Return what aapt2 says about a good app, with some changes."""
    values = {
        "name": APP_ID,
        "versionCode": VALUES["version_code"],
        "versionName": VALUES["version"],
        "label": VALUES["app_name"],
        "extra": "",
    } | changes
    own = f"{APP_ID}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
    lines = [
        "package: name='{name}' versionCode='{versionCode}' versionName='{versionName}'",
        *(
            f"uses-permission: name='{name}'"
            for name in sorted(gate.PERMISSIONS | {own})
        ),
        "application-label:'{label}'",
        "application-label-nl:'{label}'",
        "application: label='{label}' icon='res/a.xml'",
        "{extra}",
    ]
    return "\n".join(lines).format(**values)


class TextTest(unittest.TestCase):
    """One text."""

    def setUp(self) -> None:
        """Use decisions of our own."""
        for name, value in (
            (
                "OWN",
                {"about": {"en": "{name}.\n\nBased on Home Assistant", "nl": "{name}"}},
            ),
            ("KEEP", {"old"}),
            ("RENAME", {"share"}),
        ):
            patch = mock.patch.object(texts, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_text_problem(self) -> None:
        """Good and wrong texts."""
        for key, language, text, problem in (
            ("share", "nl", f"Delen met {NAME}", ""),
            ("share", "fr", NAME.replace(" ", r"\u00A0"), ""),
            ("old", "nl", "Home Assistant 2020", ""),
            ("about", "en", rf"{NAME}.\n\nBased on Home Assistant", ""),
            ("about", "en", f"{NAME}.\n\n      Based on Home Assistant", ""),
            ("manual", "en", "http://homeassistant.local:8123", ""),
            ("about", "nl", "Home Assistant", "not our own text"),
            ("about", "fr", NAME, "not our own text"),
            ("new", "nl", "Home Assistant", "still has the old name"),
            ("new", "nl", r"Home\u00A0Asistentas", "still has the old name"),
            ("new", "nl", "HOME-ASSISTANT", "still has the old name"),
            ("new", "en", "Okay Nabu", "has the name Nabu"),
            ("new", "en", "See https://www.home-assistant.io/faq", "links to"),
            ("share", "lt", "namų asistentas", "does not have our name"),
            ("share", "fr", rf"l\'{NAME}", "wrong word"),
            ("share", "nl", f"{NAME} en HA", "wrong word"),
        ):
            with self.subTest(text, key=key, language=language):
                found = gate.text_problem(key, language, text, VALUES)
                self.assertIn(problem, found)
                self.assertEqual(bool(problem), bool(found))

    def test_missing_translations(self) -> None:
        """An app in English only does not pass."""
        findings = list(gate.check_texts({("share", "en"): NAME}, VALUES))
        self.assertIn("only 1 languages, the translations are missing", findings)
        self.assertIn("nl: only 0 of 1 texts with our name", findings)


class CodeTest(unittest.TestCase):
    """Strings in the code."""

    def test_allowed(self) -> None:
        """What stays is in the lists, with a reason."""
        allowed = {
            "https://home-assistant.io/android",
            "https://companion.home-assistant.io/docs/core/sensors#battery-sensors",
            "Home Assistant/2026.12.3-pp1-2680810 (",
            "Home Assistant",
            "Error receiving zones from Home Assistant",
            "Lio/homeassistant/companion/android/HomeAssistantApplication;",
            "HomeAssistantDB",
        }
        self.assertEqual(list(gate.check_code(allowed)), [])

    def test_new(self) -> None:
        """Everything else is a finding."""
        for text in (
            "Home Assistant has stopped",
            "Open Home Foundation",
            "https://www.home-assistant.io/privacy/",
            "https://home-assistant.io/android/other",
            "https://discord.gg/home-assistant",
            "https://github.com/home-assistant/android/issues",
        ):
            with self.subTest(text):
                self.assertEqual(len(list(gate.check_code({text}))), 1)

    def test_kotlin(self) -> None:
        """Comments do not count, and a variable splits a text."""
        source = """
            /** Opens "Home Assistant". See https://a.b */
            val a = "one $name two" // "three"
            val b = "https://x.y/${id("z")}/" + 'c'
            val c = \"\"\"four
            five\"\"\"
        """
        self.assertEqual(
            list(gate.kotlin_strings(source)),
            ["one ", " two", "https://x.y/", "/", "four\n            five"],
        )

    def test_colors(self) -> None:
        """The blue in any spelling, and no other color."""
        for text, blue in (
            ("val a = Color(0xFF03A9F4)", "03A9F4"),
            ("val a = 0xff03a9f4L", "03A9F4"),
            ('<color name="a">#1F03A9F4</color>', "03A9F4"),
            ('<path android:fillColor="#03a9f4"/>', "03A9F4"),
            ('<color name="a">#44739E</color>', "44739E"),
            ('<path android:pathData="M03A9F4"/> #039BE5 #F403A9F #FFF', ""),
        ):
            with self.subTest(text):
                findings = list(gate.check_colors("x", gate.source_colors(text)))
                wanted = [f"x still has the blue of Home Assistant: {blue}"]
                self.assertEqual(findings, wanted if blue else [])

    def test_colors_in_all_files(self) -> None:
        """The gate looks in the code, the values and the drawings."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        blue = {
            "app/src/main/kotlin/a/Theme.kt": "val a = Color(0xFF009AC7)",
            "common/src/main/res/values-night/colors.xml": "<color>#192d36</color>",
            "webrtc/src/main/res/drawable/a.xml": '<path a:fillColor="#03A9F4"/>',
        }
        for name, text in (
            *blue.items(),
            ("app/src/main/AndroidManifest.xml", ""),
            ("common/src/main/AndroidManifest.xml", ""),
            ("gradle.properties", ""),
            ("wear/src/main/kotlin/Color.kt", "Color(0xFF03A9F4)"),
        ):
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            findings = list(gate.check_source(root))
        found = {text.split()[0] for text in findings if "has the blue" in text}
        self.assertEqual(found, blue.keys())

    def test_addresses(self) -> None:
        """Notifications go to our address and never to the official one."""
        ours = {VALUES["push_url"]}
        self.assertEqual(list(gate.check_addresses(ours, VALUES, "push_url")), [])
        self.assertEqual(len(list(gate.check_addresses(set(), VALUES, "push_url"))), 1)
        for text in ("https://mobile-apps.home-assistant.io/x", "Lio/sentry/Sentry;"):
            with self.subTest(text):
                findings = list(gate.check_addresses(ours | {text}, VALUES, "push_url"))
                self.assertEqual(len(findings), 1)


class ManifestTest(unittest.TestCase):
    """What the app tells Android."""

    def test_good(self) -> None:
        """Our links, NFC tags and our own id."""
        source = f"""<manifest>
            <data android:scheme="homeassistant" android:host="navigate" />
            <data android:host="www.home-assistant.io" android:pathPrefix="/tag/" />
            <provider android:authorities="{APP_ID}.provider" />
            <!-- <data android:host="my.home-assistant.io" /> -->
            <service android:name="androidx.health.X" tools:node="remove" />
        """
        elements = gate.source_manifest(source)
        self.assertEqual(len(elements), 3)
        self.assertEqual(list(gate.check_manifest(elements, APP_ID)), [])

    def test_wrong(self) -> None:
        """Every rule finds something."""
        for tag, values, finding in (
            ("intent-filter", {"autoVerify": "true"}, "asks a website"),
            ("data", {"host": "my.home-assistant.io"}, "opens links"),
            (
                "data",
                {"host": "www.home-assistant.io", "pathPrefix": "/x"},
                "opens links",
            ),
            (
                "uses-permission",
                {"name": "android.permission.health.READ_STEPS"},
                "health",
            ),
            ("service", {"name": "androidx.health.platform.X"}, "health"),
            ("meta-data", {"name": "com.google.android.gms.car.application"}, "Auto"),
            ("action", {"name": "androidx.car.app.CarAppService"}, "Auto"),
            ("meta-data", {"name": "io.sentry.dsn"}, "crash reports"),
            ("provider", {"authorities": f"{gate.OFFICIAL_ID}.provider"}, "clashes"),
            ("application", {"debuggable": "true"}, "debug build"),
        ):
            with self.subTest(finding, values=values):
                (found,) = gate.check_manifest([(tag, values)], APP_ID)
                self.assertIn(finding, found)


class AppTest(unittest.TestCase):
    """The finished app."""

    def test_badging(self) -> None:
        """Id, version, name and permissions."""
        self.assertEqual(list(gate.check_badging(badging(), VALUES)), [])
        for changes, finding in (
            ({"name": gate.OFFICIAL_ID}, "name is"),
            ({"versionCode": "1"}, "versionCode is 1"),
            ({"versionName": "2026.12.3"}, "versionName is"),
            ({"label": "Home Assistant"}, "the name under the icon"),
            (
                {"extra": "application-label-fr:'Home Assistant'"},
                "the name under the icon",
            ),
            ({"extra": "uses-permission: name='a.b.C'"}, "new permission: a.b.C"),
            (
                {"extra": "uses-permission-sdk-23: name='a.b.C'"},
                "new permission: a.b.C",
            ),
        ):
            with self.subTest(changes):
                (found,) = gate.check_badging(badging(**changes), VALUES)
                self.assertIn(finding, found)

    def test_permission_is_gone(self) -> None:
        """The list stays exact."""
        text = badging().replace("uses-permission: name='android.permission.NFC'", "")
        (found,) = gate.check_badging(text, VALUES)
        self.assertIn("gone, remove it from PERMISSIONS: android.permission.NFC", found)

    def test_images(self) -> None:
        """An official logo under any name, and a missing image of ours."""
        ours = {f"res/{i}": data for i, data in enumerate(images.our_images().values())}
        self.assertEqual(list(gate.check_images(ours)), [])
        mark = next(iter(json.loads(images.FILE.read_text("utf-8"))["logos"]))
        with mock.patch.object(images, "fingerprints", return_value={mark}):
            (found,) = gate.check_images({"res/Ab.xml": b""})
        self.assertRegex(found, "res/Ab.xml is an official logo: ")
        missing = list(gate.check_images({}))
        self.assertEqual(len(missing), len(ours))

    def test_signature(self) -> None:
        """Unsigned, or signed with the key of a developer."""
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        for certificates, finding in (
            ([], "not signed"),
            ([b"0\x82 CN=Android Debug, O=Android"], "debug key"),
        ):
            with self.subTest(finding):
                (found,) = gate.check_signature(certificates)
                self.assertIn(finding, found)
        self.assertEqual(list(gate.check_signature([b"CN=Power Labs"])), [])


def part(*data: bytes) -> bytes:
    """Return a block that starts with its length, as in a signature."""
    joined = b"".join(data)
    return struct.pack("<I", len(joined)) + joined


class ApkTest(unittest.TestCase):
    """Read the format of an app."""

    def setUp(self) -> None:
        """Make a folder."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def app(self, block: bytes = b"", output: str = "", **files: bytes) -> apk.Apk:
        """Return an app with a signature, and an aapt2 that says `output`."""
        file = self.root / "x.apk"
        with zipfile.ZipFile(file, "w") as target:
            target.writestr("classes.dex", dex("Hello", "é" * 100))
            target.writestr("classes2.dex", dex("World"))
            for name, data in files.items():
                target.writestr(name, data)
        data = file.read_bytes()
        end = data.rindex(b"PK\x05\x06")
        (directory,) = struct.unpack_from("<I", data, end + 16)
        if block:
            size = struct.pack("<Q", len(block) + 24)
            block = size + block + size + b"APK Sig Block 42"
        file.write_bytes(
            data[:directory]
            + block
            + data[directory : end + 16]
            + struct.pack("<I", directory + len(block))
            + data[end + 20 :]
        )
        (self.root / "output").write_text(output, encoding="utf-8")
        tool = self.root / "aapt2"
        tool.write_text(f'#!/bin/sh\ncat "{self.root}/output"\n')
        tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
        return apk.Apk(file, str(tool))

    def test_strings(self) -> None:
        """The strings of all files with code."""
        self.assertEqual(self.app().code_strings(), {"Hello", "é" * 100, "World"})

    def test_colors(self) -> None:
        """A blue in the code, a drawing and the values, but not in another number."""
        blue = b"\xf4\xa9\x03"
        value = bytes(40) + b"\x08\0\0"
        files = {
            # A number of 4 bytes, one of 8, and how the newer screens keep a color.
            # Each goes to register 10, and that is the same byte as a new line.
            "classes3.dex": dex() + b"\x14\n" + blue + b"\xff",
            "classes4.dex": dex() + b"\x18\n" + blue + b"\xff\0\0\0\0",
            "classes5.dex": dex() + b"\x18\n\0\0\0\0" + blue + b"\xff",
            "res/a.xml": value + b"\x1c" + blue + b"\xff",
            "res/b.xml": value + b"\x1d" + blue + b"\x1f",
            # What is in front looks like the start of a color too
            "resources.arsc": value + b"\x1c\x08\0\0\x1c" + blue + b"\xff",
        }
        other = {
            "classes6.dex": dex() + b"\x15\1" + blue + b"\xff",
            "classes7.dex": dex() + b"\x18\1" + blue + b"\xff\1\1\1\1",
            "res/c.xml": value + b"\x10" + blue + b"\xff",
            "res/d.bin": value + b"\x1c" + blue + b"\xff",
        }
        app = self.app(output=badging(), **files, **other)
        with contextlib.redirect_stdout(io.StringIO()):
            findings = list(gate.check_apk(app.path, app.aapt2))
        self.assertEqual(
            [text for text in findings if "has the blue" in text],
            [f"{name} still has the blue of Home Assistant: 03A9F4" for name in files],
        )

    def test_certificates(self) -> None:
        """Both kinds of signature, next to other data."""
        signer = part(
            part(part(b"digests"), part(part(b"one"), part(b"two")), b"\0\0\0\0")
        )
        for kind in (0x7109871A, 0xF05368C0):
            pairs = b"".join(
                struct.pack("<QI", len(value) + 4, name) + value
                for name, value in ((0x42726577, b"padding"), (kind, part(signer)))
            )
            with self.subTest(hex(kind)):
                self.assertEqual(self.app(pairs).certificates(), [b"one", b"two"])
        self.assertEqual(self.app().certificates(), [])

    def test_resources(self) -> None:
        """Texts can have more than one line."""
        output = (
            "Binary APK\nPackage name=x id=7f\n  type string id=12 entryCount=2\n"
            '    resource 0x7f120000 string/a\n      () "One\n\n      two"\n'
            '      (nl) "Een"\n  type raw id=11 entryCount=1\n'
            "    resource 0x7f110000 raw/b\n      () (file) res/M7.json\n"
        )
        self.assertEqual(
            list(self.app(output=output).resources()),
            [
                ("string/a", "", '"One\n\n      two"'),
                ("string/a", "nl", '"Een"'),
                ("raw/b", "", "(file) res/M7.json"),
            ],
        )

    def test_manifest(self) -> None:
        """The attributes that the gate looks at."""
        android = "http://schemas.android.com/apk/res/android"
        output = (
            f"N: android={android} (line=2)\n  E: manifest (line=2)\n"
            '    A: package="a.b" (Raw: "a.b")\n      E: application (line=9)\n'
            f"        A: {android}:debuggable(0x0101000f)=true\n"
            f'        A: {android}:name(0x01010003)="a.C" (Raw: "a.C")\n'
        )
        self.assertEqual(
            self.app(output=output).manifest(),
            [
                ("manifest", {"package": "a.b"}),
                ("application", {"debuggable": "true", "name": "a.C"}),
            ],
        )


def dex(*strings: str) -> bytes:
    """Return the parts of a file with code that hold the strings."""
    body, offsets = b"", []
    start = 0x70 + 4 * len(strings)
    for text in strings:
        offsets.append(start + len(body))
        size = len(text)
        length = (
            bytes([size]) if size < 0x80 else bytes([0x80 | size & 0x7F, size >> 7])
        )
        body += length + text.encode() + b"\0"
    header = bytearray(0x70)
    struct.pack_into("<II", header, 0x38, len(strings), 0x70)
    return bytes(header) + struct.pack(f"<{len(strings)}I", *offsets) + body


if __name__ == "__main__":
    unittest.main()
