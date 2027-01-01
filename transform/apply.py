"""Turn the source of the official Home Assistant app into Power Pilot.

apply.py <dir>    the folder that fetch.py made

Every edit names the exact text that it changes and how often it is there. When
Home Assistant changes that text, this stops and lists all edits that need
attention. The names and addresses come from pins.json.
"""

import hashlib
import json
from pathlib import Path
import re
import sys

sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]

import colors
import images
import pins
import texts

APP = "app/src/main/kotlin/io/homeassistant/companion/android"
COMMON = "common/src/main/kotlin/io/homeassistant/companion/android"
GRADLE = "build-logic/convention/src/main/kotlin"
MANIFEST = "app/src/main/AndroidManifest.xml"
OVERLAY = Path(__file__).parent / "overlay"
# The files in overlay/ replace these versions of the official ones
REPLACED = {
    f"{APP}/loading/LoadingScreen.kt": "c12d0175a2d6acb95f05",
}
TEAL = "04A695"


class EditError(Exception):
    """The edits do not fit the source."""


class Tree:
    """The source of the app. Remembers every edit that does not fit."""

    def __init__(self, root: Path) -> None:
        """Start without errors."""
        self.root = root
        self.errors = []

    def _edit(self, file: str, count: int, what: str, edit) -> None:
        """Change a file with `edit`, that returns the new text and a count."""
        path = self.root / file
        if not path.is_file():
            self.errors.append(f"{file}: this file is gone")
            return
        text, found = edit(path.read_text("utf-8"))
        if found != count:
            self.errors.append(f"{file}: expected {count}x, found {found}x:\n{what}")
            return
        path.write_text(text, encoding="utf-8")

    def sub(self, file: str, old: str, new: str, count: int = 1) -> None:
        """Replace an exact text that is there exactly `count` times."""
        self._edit(
            file, count, old, lambda text: (text.replace(old, new), text.count(old))
        )

    def after(self, file: str, anchor: str, new: str) -> None:
        """Add a text after one that is there exactly once."""
        self.sub(file, anchor, anchor + new)

    def drop_lines(self, file: str, part: str, count: int) -> None:
        """Remove all lines with a text."""

        def edit(text: str) -> tuple:
            lines = text.splitlines(keepends=True)
            kept = [line for line in lines if part not in line]
            return "".join(kept), len(lines) - len(kept)

        self._edit(file, count, f"lines with {part}", edit)

    def drop_element(self, file: str, tag: str, part: str, count: int = 1) -> None:
        """Remove all XML elements with a text in them, and everything inside."""
        element = re.compile(
            rf"[ \t]*<{tag}(?=\s)(?:[^>]*/>|[^>]*[^/]>.*?</{tag}>)\s*?\n", re.DOTALL
        )

        def edit(text: str) -> tuple:
            found = [match[0] for match in element.finditer(text) if part in match[0]]
            for block in found:
                text = text.replace(block, "", 1)
            return text, len(found)

        self._edit(file, count, f"<{tag}> with {part}", edit)

    def drop_block(self, file: str, first: str, part: str) -> None:
        """Remove the call `first(...)` that has a text in it, over all its lines.

        The code of Home Assistant is formatted by a tool, so the call ends at the
        first ")" that starts as far to the right as the call.
        """
        block = re.compile(
            rf"^([ \t]*){re.escape(first)}\(\n(?:\1[ \t]+.*\n|\n)*\1\)\n", re.MULTILINE
        )

        def edit(text: str) -> tuple:
            found = [match[0] for match in block.finditer(text) if part in match[0]]
            for call in found:
                text = text.replace(call, "", 1)
            return text, len(found)

        self._edit(file, 1, f"{first}(...) with {part}", edit)

    def check(self) -> None:
        """Stop when an edit did not fit."""
        if self.errors:
            raise EditError(
                "The layer does not fit this version, look at what Home Assistant "
                f"changed. {len(self.errors)} x:\n\n" + "\n\n".join(self.errors)
            )


def set_identity(tree: Tree, values: dict) -> None:
    """Make it another app for Android and for the server."""
    app_id, version = values["application_id"], values["version"]
    # Only the id. The names of the Kotlin packages stay, so no file has to move
    file = f"{GRADLE}/AndroidApplicationConventionPlugin.kt"
    tree.sub(file, "applicationId = APPLICATION_ID", f'applicationId = "{app_id}"')
    # The official version comes from a Git tag, and only without any edits
    tree.sub(
        file, "versionName = project.version.toString()", f'versionName = "{version}"'
    )
    tree.sub(
        "common/build.gradle.kts",
        "val versionName = project.version.toString()",
        f'val versionName = "{version}"',
    )
    file = f"{GRADLE}/AndroidFullMinimalFlavorConventionPlugin.kt"
    tree.sub(file, 'applicationIdSuffix = ".minimal"', 'applicationIdSuffix = ""')
    tree.sub(file, 'versionNameSuffix = "-minimal"', 'versionNameSuffix = ""')
    # The apps that an NFC tag can open. Both flavors have the same id now
    tree.sub(
        file,
        "val values = productFlavors.joinToString {\n"
        '                        "\\"${it.applicationId ?: defaultConfig.applicationId}'
        '${it.applicationIdSuffix}\\""\n'
        "                    }",
        'val values = "\\"${defaultConfig.applicationId}\\""',
    )
    # Under the icon. The name in the texts is another one, see texts.py
    tree.sub(
        MANIFEST,
        'android:label="@string/app_name"',
        f'android:label="{values["app_name"]}"',
    )
    # How the phone introduces itself to the server
    file = f"{COMMON}/common/data/integration/impl/IntegrationRepositoryImpl.kt"
    tree.sub(
        file,
        'APP_ID = "io.homeassistant.companion.android"',
        f'APP_ID = "{app_id}"',
    )
    tree.sub(file, 'APP_NAME = "Home Assistant"', f'APP_NAME = "{values["name"]}"')
    # The build wants this file, although this flavor does not use Firebase. The
    # official repository has an example without any secret.
    example = tree.root / ".github/mock-google-services.json"
    if example.is_file():
        clients = json.loads(example.read_text("utf-8"))
        for client in clients["client"]:
            client["client_info"]["android_client_info"]["package_name"] = app_id
        del clients["client"][1:]
        (tree.root / "app/src/minimal/google-services.json").write_text(
            json.dumps(clients, indent=2) + "\n", encoding="utf-8"
        )
    else:
        tree.errors.append(".github/mock-google-services.json: this file is gone")


def set_addresses(tree: Tree, values: dict) -> None:
    """Send nobody and nothing to the servers of Home Assistant."""
    server = "https://mobile-apps.home-assistant.io/api"
    tree.sub(
        "gradle.properties",
        f"homeAssistantAndroidPushUrl={server}/sendPush/android/v1\n",
        f"homeAssistantAndroidPushUrl={values['push_url']}\n",
    )
    tree.sub(
        "gradle.properties",
        f"homeAssistantAndroidRateLimitUrl={server}/checkRateLimits\n",
        f"homeAssistantAndroidRateLimitUrl={values['rate_limit_url']}\n",
    )
    # Support, privacy and release notes. The help pages about one function stay,
    # because we do not have those. gate.py knows which ones.
    site = values["site_url"]
    tree.sub(
        "app/src/main/res/xml/preferences.xml",
        "https://companion.home-assistant.io",
        site,
        2,
    )
    tree.sub(
        f"{APP}/settings/SettingsFragment.kt",
        "https://www.home-assistant.io/privacy/",
        site,
    )
    tree.sub(
        f"{APP}/changelog/ChangelogViewModel.kt",
        "releaseUrl = RELEASE_TAG_URL_PREFIX + versionWithoutFlavor",
        "releaseUrl = RELEASE_TAG_URL_PREFIX",
    )
    tree.sub(
        f"{APP}/changelog/ChangelogViewModel.kt",
        "https://github.com/home-assistant/android/releases/tag/",
        site,
    )
    tree.sub(
        f"{APP}/onboarding/OnboardingNavigation.kt",
        "https://companion.home-assistant.io/docs/getting_started/",
        site,
    )
    tree.sub(
        f"{COMMON}/common/util/FailFastHandlers.kt",
        "https://github.com/home-assistant/android/issues/new",
        site,
    )
    # One button for help instead of the documentation, forum, chat and GitHub
    file = f"{APP}/frontend/error/FrontendConnectionErrorScreen.kt"
    tree.sub(
        file, "https://companion.home-assistant.io/docs/troubleshooting/faqs/", site
    )
    for name in ("URL_COMMUNITY_FORUM", "URL_DISCORD", "URL_GITHUB_ISSUES"):
        tree.drop_block(file, "HAIconButton", name)
        tree.drop_lines(file, f"private const val {name} = ", 1)
    # The page of Home Assistant behind this link offers the official app
    tree.sub(
        f"{APP}/settings/server/ServerSettingsFragment.kt",
        "https://my.home-assistant.io/invite/#url=",
        "homeassistant://invite/#url=",
    )


def clean_manifest(tree: Tree) -> None:
    """Remove what a store does not allow us, or what can not work for us.

    The part for Android Auto is in the manifest of the full flavor. We do not
    build that one, and gate.py stops when it comes back.
    """
    # Android asks these websites if the app may open their links, and they only
    # know the official app. homeassistant:// and scanned NFC tags keep working.
    tree.drop_element(MANIFEST, "intent-filter", '"my.home-assistant.io"', 2)
    tree.drop_element(MANIFEST, "intent-filter", '"/get-mobile-app"')
    tree.sub(MANIFEST, '<intent-filter android:autoVerify="true">', "<intent-filter>")
    tree.drop_lines(MANIFEST, "<tools:validation testUrl=", 2)
    # The list of all apps on the phone. Apps with an icon are enough to choose
    # one for a sensor, or to open one from a notification. The app that speaks a
    # notification aloud often has no icon, so that one is named.
    tree.sub(
        MANIFEST,
        '    <uses-permission android:name="android.permission.QUERY_ALL_PACKAGES"\n'
        '        tools:ignore="QueryAllPackagesPermission" />\n',
        "    <queries>\n"
        "        <intent>\n"
        '            <action android:name="android.intent.action.MAIN" />\n'
        '            <category android:name="android.intent.category.LAUNCHER" />\n'
        "        </intent>\n"
        "        <intent>\n"
        '            <action android:name="android.intent.action.MAIN" />\n'
        '            <category android:name="android.intent.category.HOME" />\n'
        "        </intent>\n"
        "        <intent>\n"
        '            <action android:name="android.intent.action.TTS_SERVICE" />\n'
        "        </intent>\n"
        "    </queries>\n",
    )
    # Health data
    tree.drop_lines(MANIFEST, '"android.permission.health.', 26)
    tree.drop_element(MANIFEST, "activity", "HealthConnectPermissionActivity")
    tree.drop_element(MANIFEST, "activity-alias", "HealthConnectPermissionActivity")
    tree.sub(
        f"{APP}/sensors/HealthConnectSensorManager.kt",
        "return HealthConnectClient.getSdkStatus(applicationContext) "
        "== HealthConnectClient.SDK_AVAILABLE",
        "return false // Power Pilot does not read health data",
    )
    tree.sub(
        f"{APP}/changelog/ChangelogViewModel.kt",
        "    requiresFlavor == ChangelogFlavor.NONE "
        "|| requiresFlavor.flavorName == flavor\n",
        "    (requiresFlavor == ChangelogFlavor.NONE "
        "|| requiresFlavor.flavorName == flavor) &&\n"
        "        // Power Pilot does not read health data\n"
        "        (action as? ChangelogAction.OpenSensor)"
        '?.sensorId?.startsWith("health_connect") != true\n',
    )
    # Parts that the libraries for health and for cars add by themselves
    tree.after(
        MANIFEST,
        '        tools:targetApi="tiramisu">\n',
        "\n"
        "        <service\n"
        '            android:name="androidx.health.platform.client.impl.sdkservice.HealthDataSdkService"\n'
        '            tools:node="remove" />\n'
        "        <activity\n"
        '            android:name="androidx.car.app.CarAppPermissionActivity"\n'
        '            tools:node="remove" />\n'
        "        <receiver\n"
        '            android:name="androidx.car.app.notification.CarAppNotificationBroadcastReceiver"\n'
        '            tools:node="remove" />\n',
    )


def set_brand(tree: Tree, values: dict) -> None:
    """Show our name and the color of our logo where the code has them."""
    name = values["name"]
    # The check of the connection reads the name of the server. Official servers
    # keep working too.
    tree.sub(
        f"{COMMON}/common/data/connectivity/DefaultConnectivityChecker.kt",
        "name == HOME_ASSISTANT_NAME",
        f'name == HOME_ASSISTANT_NAME || name == "{name}"',
    )
    tree.sub(
        f"{APP}/util/DataUriDownloadManager.kt",
        '"Home Assistant ${SimpleDateFormat(',
        f'"{name} ${{SimpleDateFormat(',
    )
    # The name of the file when a user shares the log
    tree.sub(
        f"{APP}/settings/log/LogFragment.kt",
        "/homeassistant_companion_log_",
        f"/{re.sub(r'[^a-z0-9]+', '_', name.lower())}_log_",
    )
    # The circle behind our logo while the app searches for a server, and a hint.
    # Then the dots around that circle.
    tree.sub(
        f"{COMMON}/common/compose/theme/HAColors.kt",
        "    val Blue = Color(0xFF18BCF2)\n",
        f"    val Blue = Color(0xFF{TEAL})\n",
    )
    tree.sub("app/src/main/res/drawable/dots.xml", "18BCF2", TEAL, 2)
    # White behind our icon. The icon of the voice assistant is white itself, so
    # that one gets a color of its own.
    color = '    <color name="colorLauncherBackground">'
    tree.sub(
        "common/src/main/res/values/colors.xml",
        f"{color}#18BCF2</color>\n",
        f"{color}#FFFFFF</color>\n"
        f'    <color name="colorAssistLauncherBackground">#{TEAL}</color>\n',
    )
    tree.sub(
        "app/src/main/res/mipmap-anydpi-v26/ic_assist_launcher.xml",
        "@color/colorLauncherBackground",
        "@color/colorAssistLauncherBackground",
    )


def set_colors(tree: Tree) -> None:
    """Make everything teal that is still blue."""
    for file, counts in colors.FILES.items():
        for old, count in counts.items():
            tree.sub(file, old, colors.TEAL_FOR[old], count)


def add_files(tree: Tree, values: dict) -> None:
    """Add our own files, and say in the list of licences where the app comes from."""
    for file, expected in REPLACED.items():
        target = tree.root / file
        official = target.read_bytes() if target.is_file() else b""
        found = hashlib.sha256(official).hexdigest()[:20]
        if found != expected:
            tree.errors.append(
                f"{file}: the official file is another one now. Look if our file in "
                f"transform/overlay needs a change too, then write {found} in REPLACED"
            )
        else:
            target.write_bytes((OVERLAY / file).read_bytes())
    name = values["name"]
    licences = tree.root / "config/aboutlibraries/libraries"
    if not licences.is_dir():
        tree.errors.append("config/aboutlibraries/libraries: this folder is gone")
        return
    (licences / "home_assistant_android.json").write_text(
        json.dumps(
            {
                "uniqueId": "io.homeassistant.companion:android",
                "developers": [{"name": "The Home Assistant Authors"}],
                "artifactVersion": values["upstream"],
                "name": f"{name} is based on the Home Assistant app",
                "description": f"Power Labs changed the name, the images and a few "
                f"functions. {name} is not affiliated with or endorsed by Home "
                "Assistant or the Open Home Foundation.",
                "website": "https://github.com/home-assistant/android",
                "licenses": ["Apache-2.0"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main(root: str) -> None:
    """Apply everything."""
    tree = Tree(Path(root))
    values = pins.read()
    summary = []
    # An error does not stop it at once, so that one run shows all of them. The
    # images come first, because some edits change one.
    try:
        summary.append(images.apply(tree.root))
    except images.ImageError as err:
        tree.errors.append(str(err))
    set_identity(tree, values)
    set_addresses(tree, values)
    clean_manifest(tree)
    set_brand(tree, values)
    set_colors(tree)  # After set_brand(), that gives one blue the teal of the logo
    add_files(tree, values)
    try:
        summary += texts.apply(tree.root, values)
    except texts.TextError as err:
        tree.errors.append(str(err))
    tree.check()
    print("\n".join(summary))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try:
        main(sys.argv[1])
    except EditError as err:
        raise SystemExit(str(err)) from err
