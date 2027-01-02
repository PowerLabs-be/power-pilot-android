"""Check the result. Any finding fails the build.

gate.py source <dir>                    the source after apply.py
gate.py apk <file.apk> --aapt2 <path>   the finished app

The edits handle what they know. This looks at the result without knowing the
edits, so it also finds a name, a link or a logo that is new in a release. For
colors it uses the table in colors.py: it finds those in a new place, but not a new
shade of blue.
"""

from collections.abc import Iterator
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]

import apk
import colors
import images
import pins
import texts

# Links to Home Assistant, its chat and its repositories
_THEIR_LINK = re.compile(
    r"(?i)home-?assistant\.io(?!\w)|openhomefoundation|nabucasa|discord\.(?:com|gg)"
    r"|github\.com/(?:home-assistant|NabuCasa)|apps/testing/|\?id=io\.homeassistant"
)
# The ones that may stay. A link that fits none of these is a finding.
ALLOWED_LINKS = {
    "How one function or sensor works. We have no such pages yet": (
        r"https://companion\.home-assistant\.io/docs/\S+",
        r"https://www\.home-assistant\.io/integrations/matter#\S+",
        r"https://www\.home-assistant\.io/voice_control/android/",
    ),
    "About an old version of the official server": (
        r"https://www\.home-assistant\.io/latest-security-alert/",
    ),
    "Core only lets the app sign in with exactly this name": (
        r"https://home-assistant\.io/android",
    ),
    "What is written on an NFC tag": (r"https://www\.home-assistant\.io/tag/",),
    "Handles links that the manifest no longer sends to the app": (
        r"https://my\.home-assistant\.io/redirect/",
        r"(?:my|www)\.home-assistant\.io",
    ),
    "Examples for developers, no user sees them": (
        r"https://companion\.home-assistant\.io/",
        r"https://www\.home-assistant\.io",
        r"http://my\.homeassistant\.io",
        r"https://github\.com/home-assistant/android/releases/tag/2026\.7\.6",
        r"Kept for backwards compatibility see \S+",
    ),
}
# Any way to write the name in a text, also one that texts.py does not know
_ANY_SPELLING = re.compile(r"(?i)home\W{0,3}ass?i(?!stant\.local)")
# Other names that a user could see. The last one is the name of a file with the log.
_THEIR_NAME = re.compile(
    r"Home[ \u00a0]Assistant|Nabu|Casita|Open Home Foundation|\bOHF\b"
    r"|homeassistant_companion_log"
)
# The start of the strings that may stay, in the code only
ALLOWED_NAMES = {
    "The name the app gives to the server, and the name of an official server": (
        "Home Assistant/",
        "Home Assistant",
    ),
    "The wake word is what the speech model listens to": ("Okay Nabu",),
    "An example for developers, no user sees it": (
        "Unable to reach your Home Assistant server",
        "Legacy fallback for Home Assistant servers older than",
    ),
    "Lines in the log of the app": (
        ") from Home Assistant",
        " from Home Assistant, not resolved.",
        " was removed from Home Assistant",
        "Error receiving zones from Home Assistant",
        "Event sent to Home Assistant",
        "Event successfully sent to Home Assistant",
        "Get zones from Home Assistant for listing zones",
        "Issue sending event to Home Assistant",
        "Issue sharing with Home Assistant",
        "Sending action call to Home Assistant",
        "Unable to load actions from Home Assistant",
        "Unable to send event data to Home Assistant",
        "Unable to send event to Home Assistant",
        "Unable to send tag to Home Assistant.",
    ),
}
# "Home Assistant" itself may only be the whole string
_WHOLE_ONLY = {"Home Assistant"}
OFFICIAL_PUSH = "mobile-apps.home-assistant.io"
# A Firebase project in the code: the id of an app, or a key. Ours is not there, but
# in the file google-services.json
_PROJECT = re.compile(r"\b\d:\d+:android:[0-9a-f]+|AIza[\w-]{35}")
# Lets Firebase send to Google when each notification arrives. It is off without this
_REPORTS = "delivery_metrics_exported_to_big_query_enabled"
OFFICIAL_ID = "io.homeassistant.companion.android"
# Every permission that the app may ask for. A store asks a reason for some, so a
# new one needs a decision.
PERMISSIONS = {
    "android.permission." + name
    for name in """
    ACCESS_BACKGROUND_LOCATION ACCESS_COARSE_LOCATION ACCESS_FINE_LOCATION
    ACCESS_LOCAL_NETWORK ACCESS_NETWORK_STATE ACCESS_NOTIFICATION_POLICY
    ACCESS_WIFI_STATE ACTIVITY_RECOGNITION BLUETOOTH BLUETOOTH_ADMIN
    BLUETOOTH_ADVERTISE BLUETOOTH_CONNECT BLUETOOTH_SCAN CALL_PHONE CAMERA
    CHANGE_WIFI_MULTICAST_STATE FOREGROUND_SERVICE FOREGROUND_SERVICE_DATA_SYNC
    FOREGROUND_SERVICE_LOCATION FOREGROUND_SERVICE_MEDIA_PLAYBACK
    FOREGROUND_SERVICE_MICROPHONE FOREGROUND_SERVICE_REMOTE_MESSAGING INTERNET
    MANAGE_ASSISTANT_AUDIO MODIFY_AUDIO_SETTINGS NFC PACKAGE_USAGE_STATS
    POST_NOTIFICATIONS POST_PROMOTED_NOTIFICATIONS READ_EXTERNAL_STORAGE
    READ_PHONE_STATE RECEIVE_BOOT_COMPLETED RECORD_AUDIO
    REQUEST_IGNORE_BATTERY_OPTIMIZATIONS SCHEDULE_EXACT_ALARM SYSTEM_ALERT_WINDOW
    USE_BIOMETRIC USE_FINGERPRINT VIBRATE WAKE_LOCK WRITE_EXTERNAL_STORAGE
    WRITE_SETTINGS
    """.split()
} | {
    "com.android.alarm.permission.SET_ALARM",
    "com.google.android.c2dm.permission.RECEIVE",  # For Firebase
    "com.google.android.gms.permission.ACTIVITY_RECOGNITION",
}
# Every library that is only in the full flavor. Most of Google's are not open source
LIBRARIES = {
    "firebase.bom",
    "firebase.messaging",
    "kotlinx.coroutines.play.services",
    "media3.datasource.cronet",
    "play.services.location",
}
# Libraries that must not be in the app, by the start of their names in the code
_UNWANTED = {
    "crash reports or statistics": (
        r"io\.sentry|com\.google\.firebase\.crashlytics"
        r"|com\.google\.android\.gms\.measurement"
    ),
    "the official app on a watch": r"androidx\.wear|com\.google\.android\.gms\.wearable",
    "Matter or Thread": (r"com\.google\.android\.gms\.(?:home|threadnetwork)"),
}
# The files that may ask if this is the full flavor. We do not want everything that
# the full one has, so a new file needs a decision.
FLAVOR_CHECKS = {
    "Shows the history of the location": {"DeveloperSettingsFragment.kt"},
    "Only the name of a message on an NFC tag": {"NFCUtil.kt"},
    "Screens for a car, nothing opens them": {
        "DomainListScreen.kt",
        "MainVehicleScreen.kt",
    },
}


def plain(text: str) -> str:
    """Return a text without the escapes of Android and with single spaces."""
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return " ".join(text.replace("\\n", " ").replace("\\", "").split())


def text_problem(key: str, language: str, text: str, values: dict) -> str:
    """Return what is wrong with one text of the app, or nothing."""
    text = plain(text)
    if key in texts.KEEP:
        return ""
    if key in texts.OWN:
        own = texts.OWN[key].get(language)
        if own and text == " ".join(own.format(**values).split()):
            return ""
        return "not our own text"
    if _THEIR_LINK.search(text):
        return "links to Home Assistant"
    if _ANY_SPELLING.search(text):
        return "still has the old name"
    if match := _THEIR_NAME.search(text):
        return f"has the name {match[0]}"
    if key in texts.RENAME and not texts.is_certain(text, values["name"]):
        return "does not have our name, or a wrong word next to it"
    return ""


def check_texts(found: dict, values: dict) -> Iterator[str]:
    """Check the texts in all languages: {(key, language): text}."""
    wrong: dict[str, list[str]] = {}
    for (key, language), text in found.items():
        if problem := text_problem(key, language, text, values):
            wrong.setdefault(problem, []).append(f"{language} {key}")
    for problem, places in sorted(wrong.items()):
        yield f"{len(places)} texts: {problem}, e.g. {', '.join(sorted(places)[:4])}"
    # Not any text, because libraries bring more languages
    languages = {language for key, language in found if key in texts.RENAME}
    if len(languages) < 40:
        yield f"only {len(languages)} languages, the translations are missing"
    # A build that removes unused texts has fewer of them
    english = {key for key in texts.RENAME if (key, "en") in found}
    if len(english) < 0.6 * len(texts.RENAME):
        yield f"only {len(english)} English texts with our name"
    for language in sorted(texts.OUR_LANGUAGES):
        known = sum((key, language) in found for key in english)
        if known < 0.9 * len(english):
            yield f"{language}: only {known} of {len(english)} texts with our name"


def check_code(strings: set[str]) -> Iterator[str]:
    """Check the strings in the code."""
    links = [re.compile(link) for group in ALLOWED_LINKS.values() for link in group]
    names = tuple(name for group in ALLOWED_NAMES.values() for name in group)
    parts = tuple(name for name in names if name not in _WHOLE_ONLY)
    for text in sorted(strings):
        if _THEIR_LINK.search(text):
            if not any(link.fullmatch(text) for link in links):
                yield f"link in the code: {text[:160]!r}"
        elif (
            _THEIR_NAME.search(text)
            and text not in _WHOLE_ONLY
            and not text.startswith(parts)
        ):
            yield f"name in the code: {text[:160]!r}"


def check_images(files: dict[str, bytes]) -> Iterator[str]:
    """Find known logos, and make sure that ours are there."""
    logos = json.loads(images.FILE.read_text("utf-8"))["logos"]
    found = set()
    for name, data in sorted(files.items()):
        marks = images.fingerprints(data)
        found |= marks
        if known := sorted({logos[mark] for mark in marks if mark in logos}):
            yield f"{name} is an official logo: {', '.join(known)}"
    for name, data in images.our_images().items():
        if not images.fingerprints(data) <= found:
            yield f"our image is missing: {name}"


def check_colors(name: str, found: set[str]) -> Iterator[str]:
    """Find the blue of Home Assistant in one file."""
    if blue := sorted(found & {old.upper() for old in colors.TEAL_FOR}):
        yield f"{name} still has the blue of Home Assistant: {', '.join(blue)}"


def check_manifest(elements: list, app_id: str) -> Iterator[str]:
    """Check what the app tells Android about itself."""
    for tag, values in elements:
        name = values.get("name", "")
        host = values.get("host", "")
        if values.get("autoVerify") in ("true", "0xffffffff"):
            yield "a link filter asks a website for proof, and that only knows the official app"
        if "home-assistant.io" in host and values.get("pathPrefix") != "/tag/":
            yield f"opens links to {host}{values.get('pathPrefix', '')}"
        for what, pattern in (
            (
                "health data",
                r"androidx\.health|permission\.health|HEALTH_PERMISSIONS|healthdata",
            ),
            (
                "Android Auto",
                r"gms\.car\b|car\.app\.(?!connection\.)|HaCarAppService|permission\.CAR_",
            ),
            ("crash reports", r"(?i)sentry"),
            ("a watch", r"(?i)wear"),
            ("Matter", r"\.matter\.|gms\.home\b|gms\.metadata\b"),
        ):
            if re.search(pattern, name or host):
                yield f"{what}: <{tag}> {name or host}"
        for authority in filter(None, values.get("authorities", "").split(";")):
            if tag == "provider" and authority.startswith(OFFICIAL_ID):
                yield f"clashes with the official app: {authority}, use {app_id}"
        if tag == "application" and values.get("debuggable") in ("true", "0xffffffff"):
            yield "this is a debug build"


def check_addresses(strings: set[str], values: dict, *names: str) -> Iterator[str]:
    """Check where notifications go."""
    for name in names:
        if values[name] not in strings:
            yield f"{name} of pins.json is not used"
    if any(OFFICIAL_PUSH in text for text in strings):
        yield f"still uses {OFFICIAL_PUSH}"
    for text in sorted(strings):
        # Names that end in .invalid never exist
        if re.search(r"//[^/]*\.invalid\b", text):
            yield f"a placeholder instead of an address: {text[:160]!r}"
        if _PROJECT.search(text):
            yield f"uses a Firebase project in the code: {text[:160]!r}"
    for text in sorted(strings):
        if re.search(r"\bL?io[./]sentry[./]|sentry\.io", text):
            yield f"has the crash reports of Sentry: {text[:80]!r}"
            return


def check_libraries(names: set[str]) -> Iterator[str]:
    """Check the names of classes, such as a.b.C."""
    for what, pattern in _UNWANTED.items():
        library = re.compile(rf"(?:{pattern})\.")
        if found := sorted(name for name in names if library.match(name)):
            yield f"has a library for {what}: {found[0]}"


def check_blocked(elements: list, read_notifications: bool) -> Iterator[str]:
    """Check for what Google blocks in an app that comes from a website."""
    pattern = r"AccessibilityService|permission\.(?:READ|RECEIVE)_SMS"
    if not read_notifications:
        pattern += "|NotificationListenerService"
    for tag, values in elements:
        if re.search(pattern, name := values.get("name", "")):
            yield f"Google blocks an app from a website that has this: <{tag}> {name}"


def check_project(project: dict, values: dict) -> Iterator[str]:
    """Check that google-services.json has no other apps than ours."""
    for client in project["client"]:
        name = client["client_info"]["android_client_info"]["package_name"]
        if name != values["real_id"] and not name.startswith(f"{values['real_id']}."):
            yield f"google-services.json has an app that is not ours: {name}"


def check_firebase(
    elements: list, found: dict, project: dict, values: dict
) -> Iterator[str]:
    """Check that Firebase starts with our project, and with its reports off."""
    settings = {item.get("name"): item.get("value") for _, item in elements}
    if "com.google.firebase.provider.FirebaseInitProvider" not in settings:
        yield "Firebase does not start, so Google can't bring notifications"
    if settings.get(_REPORTS) in ("true", "0xffffffff"):
        yield f"Firebase reports each notification to Google: {_REPORTS}"
    # The build turns google-services.json into texts
    for client in project["client"]:
        info = client["client_info"]
        if info["android_client_info"]["package_name"] != values["application_id"]:
            continue
        for key, wanted in (
            ("gcm_defaultSenderId", project["project_info"]["project_number"]),
            ("google_api_key", client["api_key"][0]["current_key"]),
            ("google_app_id", info["mobilesdk_app_id"]),
            ("project_id", project["project_info"]["project_id"]),
        ):
            if (text := found.get((key, "en"))) != wanted:
                yield f"{key} is {text}, google-services.json has {wanted}"


# The source


_KOTLIN = re.compile(
    r'/\*.*?\*/|//[^\n]*|"""(?P<long>.*?)"""'
    r'|"(?P<short>(?:\\.|\$\{[^}]*\}|[^"\\\n])*)"',
    re.DOTALL,
)
_XML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def kotlin_strings(source: str) -> Iterator[str]:
    """Yield the texts in Kotlin code, in the parts around the variables."""
    for match in _KOTLIN.finditer(source):
        text = match["long"] or match["short"] or ""
        yield from filter(None, re.split(r"\$\{[^}]*\}|\$\w+", text))


def source_colors(source: str) -> set[str]:
    """Return the colors in code or XML, such as 0xFF03A9F4 and #03A9F4."""
    color = r"(?i)(?:#|0x)(?:[0-9a-f]{2})?([0-9a-f]{6})(?![0-9a-f])"
    return {found.upper() for found in re.findall(color, source)}


def source_manifest(text: str) -> list[tuple[str, dict[str, str]]]:
    """Return the elements of a manifest, without what the build removes."""
    text = _XML_COMMENT.sub("", text)
    return [
        (match[1], dict(re.findall(r'(?:\w+:)?(\w+)="([^"]*)"', match[2])))
        for match in re.finditer(r"<([\w-]+)\s([^>]*)>", text)
        if 'tools:node="remove"' not in match[2]
    ]


def check_flavor(root: Path) -> Iterator[str]:
    """Check what the full flavor has more than the minimal one."""
    build = (
        "app/build.gradle.kts",
        "build-logic/convention/src/main/kotlin/"
        "AndroidApplicationDependenciesConventionPlugin.kt",
    )
    found = {
        name
        for file in build
        for name in re.findall(
            r'\bfull\w+"?\((?:platform\()?(?:libs\.|")([\w.:-]+)',
            (root / file).read_text("utf-8"),
        )
    }
    for name in sorted(found - LIBRARIES):
        yield f"new library in the full flavor: {name}"
    for name in sorted(LIBRARIES - found):
        yield f"library is gone, remove it from LIBRARIES: {name}"
    allowed = set().union(*FLAVOR_CHECKS.values())
    imports = set()
    for folder in images.ROOTS:
        for file in sorted((root / folder).rglob("*.kt")):
            code = file.read_text("utf-8")
            imports.update(re.findall(r"^import ([\w.]+)", code, re.MULTILINE))
            if "BuildConfig.FLAVOR" in code and file.name not in allowed:
                yield f"{file.name} asks for the flavor, see FLAVOR_CHECKS"
    yield from check_libraries(imports)


def check_source(root: Path) -> Iterator[str]:
    """Check the source after all edits."""
    values = pins.read()
    found = {}
    for file in sorted((root / texts.RES).glob("values*/strings*.xml")):
        language = texts.language_of(file.parent.name)
        for key, text in texts.read(file).items():
            if (key, language) in found:
                yield f"{file.parent.name}: {key} is there twice"
            found[key, language] = text
    yield from check_texts(found, values)
    strings: set[str] = set()
    for folder in images.ROOTS:
        for file in sorted((root / folder).rglob("*.kt")):
            strings.update(kotlin_strings(file.read_text("utf-8")))
        for file in sorted((root / folder).rglob("*.xml")):
            code = _XML_COMMENT.sub("", file.read_text("utf-8"))
            if not file.parent.name.startswith("values"):
                strings.update(re.findall(r'="([^"]+)"', code))
            elif not file.is_relative_to(root / texts.RES):
                # Texts in a place where texts.py does not look
                strings.update(re.findall(r">([^<>]+)<", code))
        for file in sorted((root / folder).rglob("*")):
            if file.suffix in (".kt", ".xml"):
                found_colors = source_colors(file.read_text("utf-8"))
                yield from check_colors(str(file.relative_to(root)), found_colors)
    print(f"found {len(found)} texts and {len(strings)} strings in the code")
    yield from check_code(strings)
    yield from check_images(images.find(root))
    yield from check_flavor(root)
    for file in sorted((root / "app").rglob("google-services.json")):
        yield from check_project(json.loads(file.read_text("utf-8")), values)
    for folder in ("app/src/main", "app/src/full", "common/src/main"):
        file = root / folder / "AndroidManifest.xml"
        manifest = source_manifest(file.read_text("utf-8"))
        yield from check_manifest(manifest, values["application_id"])
        yield from check_blocked(manifest, values["read_notifications"])
    settings = (root / "gradle.properties").read_text("utf-8")
    addresses = {line.partition("=")[2] for line in settings.splitlines()}
    yield from check_addresses(
        addresses | strings, values, "push_url", "rate_limit_url"
    )


# The finished app


def check_badging(badging: str, values: dict) -> Iterator[str]:
    """Check the id, the version, the name and the permissions."""
    package = dict(re.findall(r"(\w+)='([^']*)'", badging.splitlines()[0]))
    for key, wanted in (
        ("name", values["application_id"]),
        ("versionCode", str(values["version_code"])),
        ("versionName", values["version"]),
    ):
        if package.get(key) != wanted:
            yield f"{key} is {package.get(key)}, pins.json has {wanted}"
    labels = set(re.findall(r"^application-label(?:-\S+)?:'(.*)'$", badging, re.M))
    if labels != {values["app_name"]}:
        yield f"the name under the icon is {sorted(labels)}, not {values['app_name']}"
    asked = set(
        re.findall(r"^uses-permission(?:-sdk-23)?: name='([^']*)'", badging, re.M)
    )
    # Every app gets this one from a library, with its own id in the name
    own = {f"{values['application_id']}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"}
    for name in sorted(asked - PERMISSIONS - own):
        yield f"new permission: {name}"
    for name in sorted(PERMISSIONS - asked):
        yield f"permission is gone, remove it from PERMISSIONS: {name}"


def check_signature(certificates: list[bytes]) -> Iterator[str]:
    """Check that the app has a real signature."""
    if not certificates:
        yield "the app is not signed"
    for certificate in certificates:
        print(f"signed by {hashlib.sha256(certificate).hexdigest()}")
        # Every computer has its own key with this name, and a known password
        if b"Android Debug" in certificate:
            yield "the app is signed with a debug key"


def check_apk(file: Path, aapt2: str) -> Iterator[str]:
    """Check the finished app."""
    values = pins.read()
    app = apk.Apk(file, aapt2)
    yield from check_badging(app.badging(), values)
    manifest = app.manifest()
    yield from check_manifest(manifest, values["application_id"])
    yield from check_blocked(manifest, values["read_notifications"])
    known = texts.RENAME | texts.OWN.keys() | texts.KEEP
    found = {}
    licences = ""
    other = set()
    for name, config, value in app.resources():
        kind, _, key = name.partition("/")
        if name == "raw/aboutlibraries":
            licences = value.split()[1]
        elif kind in ("string", "plurals", "array"):
            language = texts.language_of(f"values-{config}" if config else "values")
            if key in known or value.startswith('"'):
                found[key, language] = value[1:-1]
            else:
                other.add(value)
    yield from check_texts(found, values)
    project = json.loads(pins.FIREBASE.read_text("utf-8"))
    yield from check_firebase(manifest, found, project, values)
    strings = app.code_strings()
    names = app.zip.namelist()
    # Layouts and menus can have a text or a link too
    for name in names:
        if name.startswith("res/") and name.endswith(".xml"):
            other.update(images.binary_xml_strings(app.zip.read(name)))
    print(f"found {len(found)} texts and {len(strings)} strings in the code")
    yield from check_code(strings | other)
    # In compiled code a class is called La/b/C;
    classes = {text.lstrip("[") for text in strings if text.endswith(";")}
    yield from check_libraries({name[1:-1].replace("/", ".") for name in classes})
    yield from check_addresses(strings, values, "push_url", "rate_limit_url")
    yield from check_images(
        {
            name: app.zip.read(name)
            for name in names
            if name.startswith(("res/", "assets/"))
            and name.endswith((".xml", ".png", ".webp", ".jpg", ".gif", ".svg"))
        }
    )
    for name, found_colors in app.colors():
        yield from check_colors(name, found_colors)
    for name in names:
        if name.endswith((".json", ".html", ".txt")) and name != licences:
            text = app.zip.read(name).decode("utf-8", "replace")
            if "Home Assistant" in text or _THEIR_LINK.search(text):
                yield f"{name} has the name or a link"
    if not licences or b"is based on the Home Assistant app" not in app.zip.read(
        licences
    ):
        yield "the list of licences does not say what the app is based on"
    yield from check_signature(app.certificates())


def main(what: str = "", target: str = "", *options: str) -> int:
    """Run the checks."""
    if what == "source" and target and not options:
        findings = check_source(Path(target))
    elif what == "apk" and target and len(options) == 2 and options[0] == "--aapt2":
        findings = check_apk(Path(target), options[1])
    else:
        raise SystemExit(__doc__)
    count = 0
    for finding in dict.fromkeys(findings):
        count += 1
        print(f"gate: {finding}", file=sys.stderr)
    print(f"gate: {count} findings")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
