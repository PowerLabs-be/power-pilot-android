"""The edits stop when Home Assistant changes the text they need."""

import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import paths  # noqa: F401
import apply
import pins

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
# The places that decide what the full flavor does, as short as the edits allow. What
# has "stays" in its name is for us too.
FULL = 'BuildConfig.FLAVOR == "full"'
FLAVOR = {
    apply.MANIFEST: """<manifest>
        <activity android:name=".stays" />
        <activity
            android:name=".settings.wear.SettingsWearActivity">
            <intent-filter />
        </activity>
        <activity android:name=".settings.wear.views.SettingsWearMainView" />
        <service android:name=".onboarding.WearOnboardingListener">
            <intent-filter />
        </service>
        <service android:name=".sensors.NotificationSensorManager"
            android:permission="BIND_NOTIFICATION_LISTENER_SERVICE">
            <intent-filter />
        </service>
</manifest>
""",
    apply.FULL_MANIFEST: """<manifest>
    <uses-permission android:name="com.google.android.gms.permission.CAR_FUEL" />
    <uses-permission android:name="com.google.android.gms.permission.CAR_MILEAGE" />
    <uses-permission android:name="com.google.android.gms.permission.CAR_SPEED" />
    <application
        android:name="io.homeassistant.companion.android.HomeAssistantApplication" >
        <meta-data android:name="io.sentry.auto-init" android:value="false" />
        <meta-data android:name="io.sentry.release" android:value="x" />
        <meta-data android:name="io.sentry.dsn" android:value="x" />
        <activity
            android:name=".matter.MatterCommissioningActivity">
            <intent-filter />
        </activity>
        <service android:name=".matter.MatterCommissioningService">
            <!-- Google asks it -->
        </service>
        <meta-data android:name="stays" android:value="1"/>
        <meta-data
            android:name="androidx.car.app.minCarApiLevel"
            android:value="1"/>
        <meta-data android:name="com.google.android.gms.car.application" />
        <service android:name=".vehicle.HaCarAppService">
            <intent-filter />
        </service>
        <service
            android:name="com.google.android.gms.metadata.ModuleDependencies">
            <meta-data android:value=""/>
        </service>
        <service android:name=".data.wear.WearDnsRequestListener" />
        <service android:name=".location.stays" />
    </application>
</manifest>
""",
    f"{apply.APP}/settings/SettingsFragment.kt": f"""
        if ({FULL}) {{
            findPreference<Preference>("notification_rate_limit")
        }}
        it.isVisible = {FULL}
        isVisible = ({FULL} || isAutomotive)
""",
    f"{apply.APP}/changelog/ChangelogViewModel.kt": "flavor = BuildConfig.FLAVOR,",
    f"{apply.APP}/sensors/CarSensorManager.kt": f"(apiAvailable && {FULL})",
    f"{apply.APP}/frontend/addto/FrontendEntityAddToManager.kt": FULL,
    f"{apply.APP}/launch/LaunchViewModel.kt": FULL,
    f"{apply.APP}/notifications/MessagingManager.kt": FULL,
    f"{apply.APP}/settings/SettingViewModel.kt": FULL,
    f"{apply.APP}/websocket/WebsocketManager.kt": FULL,
    f"{apply.APP}/settings/websocket/views/WebsocketSettingView.kt": f"{FULL}\n" * 4,
    f"{apply.APP}/ApplicationModule.kt": f"""
    fun providesLocationTrackingSupport(): Boolean {{
        return {FULL}
    }}
    fun providesFcmSupport(): Boolean {{
        return {FULL}
    }}
""",
    f"{apply.FULL_CODE}/FullApplicationModule.kt": "FirebaseMessaging.getInstance().token.await()",
    f"{apply.FULL_CODE}/sensors/LocationSensorManager.kt": """
    override val name: Int
        get() = commonR.string.sensor_name_location
""",
    f"{apply.FULL_CODE}/sensors/ActivitySensorManager.kt": "return !applicationContext.isAutomotive()",
    f"{apply.APP}/sensors/GeocodeSensorManager.kt": "return Geocoder.isPresent()",
    f"{apply.APP}/sensors/NotificationListenerSensorManager.kt": "return listOf("
    "lastNotification, lastRemovedNotification, activeNotificationCount, mediaSession)",
    f"{apply.APP}/onboarding/locationsharing/LocationSharingScreen.kt": """
    val permissions = rememberLocationPermission(
        onPermissionResult = {
            onGoToNextScreen()
        },
    )
""",
    f"{apply.COMMON}/common/data/prefs/PrefsRepositoryImpl.kt": """
    override suspend fun isLocationHistoryEnabled(): Boolean {
        return !localStorage().getBoolean(PREF_LOCATION_HISTORY_DISABLED)
    }
""",
    "app/build.gradle.kts": """aboutLibraries {
}
    "fullImplementation"(libs.car.projected)
""",
    f"{apply.GRADLE}/AndroidApplicationDependenciesConventionPlugin.kt": """
    "fullImplementation"(libs.stays)
    "fullImplementation"(libs.play.services.home)
    "fullImplementation"(libs.play.services.threadnetwork)
    "fullImplementation"(libs.sentry.android.core)
    "fullImplementation"(libs.play.services.wearable)
    "fullImplementation"(libs.wear.remote.interactions)
""",
    ".github/mock-google-services.json": json.dumps(
        {
            "client": [
                {"client_info": {"android_client_info": {"package_name": name}}}
                for name in ("official", "official.minimal")
            ]
        }
    ),
}
# These go, or the ones of the minimal flavor take their place
PARTS = {
    f"{apply.FULL_CODE}/CrashHandling.kt": "sends",
    f"{apply.FULL_CODE}/settings/wear/views/More.kt": "sends",
    f"{apply.FULL_CODE}/matter/Matter.kt": "sends",
    f"{apply.FULL_CODE}/thread/Thread.kt": "sends",
    f"{apply.FULL_CODE}/onboarding/WearOnboardingListener.kt": "",
    f"{apply.FULL_CODE}/data/wear/Listener.kt": "",
    f"{apply.FULL}/res/values/wear.xml": "",
    f"{apply.FULL}/res/raw/wear_keep.xml": "",
}
EMPTY = {
    f"{apply.MINIMAL}/kotlin/io/homeassistant/companion/android/{name}": "empty"
    for name in (
        "CrashHandling.kt",
        "settings/wear/views/View.kt",
        "matter/Matter.kt",
        "thread/Thread.kt",
    )
}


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

    def test_remove(self) -> None:
        """A file or a folder goes, and one that is gone already is an error."""
        for name in ("a/b.kt", "c.kt", "stays.kt"):
            file = self.tree.root / name
            file.parent.mkdir(exist_ok=True)
            file.touch()
        self.tree.remove("a")
        self.tree.remove("c.kt")
        self.assertEqual([file.name for file in self.tree.root.iterdir()], ["stays.kt"])
        self.tree.check()
        self.tree.remove("a")
        self.assertEqual(self.tree.errors, ["a: this file is gone"])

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


class FlavorTest(unittest.TestCase):
    """Test what we take from the full flavor."""

    def setUp(self) -> None:
        """Make a place for the file of our Firebase project."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patch = mock.patch.object(apply, "FIREBASE", self.root / "google-services.json")
        patch.start()
        self.addCleanup(patch.stop)

    def edit(
        self,
        files: dict[str, str],
        *,
        push: bool = False,
        read_notifications: bool = False,
    ) -> apply.Tree:
        """Apply the edits for the flavor to some files."""
        tree = apply.Tree(Path(tempfile.mkdtemp(dir=self.root)))
        for name, text in files.items():
            file = tree.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
        values = pins.read() | {
            "push": push,
            "read_notifications": read_notifications,
        }
        apply.leave_out_parts(tree)
        apply.choose_notifications(tree, values)
        apply.set_up_push(tree, values)
        apply.guard_location(tree)
        apply.keep_location_on(tree)
        apply.turn_off_history(tree)
        return tree

    def read(self, tree: apply.Tree, folder: str = "") -> dict[str, str]:
        """Return the files of a tree."""
        return {
            file.relative_to(tree.root).as_posix(): file.read_text("utf-8")
            for file in sorted((tree.root / folder).rglob("*"))
            if file.is_file()
        }

    def test_parts(self) -> None:
        """What we do not want goes, and the rest stays."""
        tree = self.edit(FLAVOR | PARTS | EMPTY)
        tree.check()
        files = self.read(tree)
        for file, names in (
            (apply.MANIFEST, [".stays"]),
            (
                apply.FULL_MANIFEST,
                [
                    "io.homeassistant.companion.android.HomeAssistantApplication",
                    "com.google.firebase.provider.FirebaseInitProvider",
                    "stays",
                    ".location.stays",
                ],
            ),
        ):
            self.assertEqual(re.findall(r'android:name="([^"]+)"', files[file]), names)
        libraries = {
            name
            for file, text in files.items()
            if file.endswith((".kts", "Plugin.kt"))
            for name in re.findall(r"\(libs\.(.*)\)", text)
        }
        self.assertEqual(libraries, {"stays"})
        self.assertIn("lockMode = LockMode.LENIENT", files["app/build.gradle.kts"])
        # Each part is now exactly the one of the minimal flavor
        minimal = self.read(tree, apply.MINIMAL)
        self.assertEqual(minimal, EMPTY)
        for name, text in minimal.items():
            self.assertEqual(files[name.replace(apply.MINIMAL, apply.FULL)], text)
        self.assertNotIn("sends", files.values())
        self.assertFalse(
            [name for name in files if re.search(r"(?i)more|wear\w*/?listener", name)]
        )
        self.assertFalse([name for name in files if f"{apply.FULL}/res" in name])

    def test_notifications_of_other_apps(self) -> None:
        """The app can't read them, or has the official code when pins.json says so."""
        sensors = f"{apply.APP}/sensors/NotificationListenerSensorManager.kt"
        for allowed, code in ((False, "return emptyList()"), (True, FLAVOR[sensors])):
            with self.subTest(read_notifications=allowed):
                tree = self.edit(FLAVOR | PARTS | EMPTY, read_notifications=allowed)
                tree.check()
                files = self.read(tree)
                self.assertEqual(files[sensors], code)
                self.assertEqual(
                    ".sensors.NotificationSensorManager" in files[apply.MANIFEST],
                    allowed,
                )

    def test_without_push(self) -> None:
        """No place asks for the flavor any more, and Firebase does not start."""
        files = self.read(self.edit(FLAVOR | PARTS | EMPTY))
        for name, text in files.items():
            self.assertNotIn("BuildConfig.FLAVOR", text, name)
            self.assertNotIn("FirebaseMessaging", text, name)
        views = files[f"{apply.APP}/settings/websocket/views/WebsocketSettingView.kt"]
        self.assertEqual(views, '"minimal" == "full"\n' * 4)
        self.assertRegex(
            files[apply.FULL_MANIFEST],
            r'FirebaseInitProvider"\n +tools:node="remove" />\n',
        )
        project = json.loads(files[f"{apply.FULL}/google-services.json"])
        names = re.findall(r"'package_name': '(.*?)'", str(project))
        self.assertEqual(names, [pins.read()["application_id"]])

    def test_with_push(self) -> None:
        """A real address in pins.json brings the official code back, and our project."""
        ours = f'{{"package_name": "{pins.read()["application_id"]}"}}'
        apply.FIREBASE.write_text(ours, encoding="utf-8")
        tree = self.edit(FLAVOR | PARTS | EMPTY, push=True)
        tree.check()
        files = self.read(tree)
        self.assertEqual(files[f"{apply.FULL}/google-services.json"], ours)
        self.assertNotIn("FirebaseInitProvider", files[apply.FULL_MANIFEST])
        asks = {Path(name).stem for name, text in files.items() if FULL in text}
        self.assertEqual(
            asks,
            {
                "ApplicationModule",
                "SettingViewModel",
                "SettingsFragment",
                "WebsocketManager",
                "WebsocketSettingView",
            },
        )
        for name in (
            f"{apply.FULL_CODE}/FullApplicationModule.kt",
            f"{apply.APP}/settings/SettingViewModel.kt",
            f"{apply.APP}/settings/websocket/views/WebsocketSettingView.kt",
        ):
            self.assertEqual(files[name], FLAVOR[name])

    def test_push_without_our_project(self) -> None:
        """A real address needs the file of Firebase, with the id of this app."""
        for content in (None, '{"package_name": "another.app"}'):
            if content:
                apply.FIREBASE.write_text(content, encoding="utf-8")
            with self.subTest(content):
                (error,) = self.edit(FLAVOR | PARTS | EMPTY, push=True).errors
                self.assertIn("google-services.json: push_url in pins.json is a", error)
                self.assertIn(pins.read()["application_id"], error)

    def test_phone_without_google(self) -> None:
        """The first start and the lists of sensors look for the services of Google."""
        files = self.read(self.edit(FLAVOR | PARTS | EMPTY))
        for name, context in (
            (f"{apply.APP}/ApplicationModule.kt", "context"),
            (
                f"{apply.FULL_CODE}/sensors/LocationSensorManager.kt",
                "applicationContext",
            ),
            (
                f"{apply.FULL_CODE}/sensors/ActivitySensorManager.kt",
                "applicationContext",
            ),
            (f"{apply.APP}/sensors/GeocodeSensorManager.kt", "applicationContext"),
        ):
            with self.subTest(name):
                self.assertEqual(files[name].count("isGooglePlayServicesAvailable"), 1)
                self.assertIn(f"Available({context}) ==\n", files[name])

    def test_location_stays_on(self) -> None:
        """The answer to the questions of Android decides it, before the next screen."""
        files = self.read(self.edit(FLAVOR | PARTS | EMPTY))
        screen = f"{apply.APP}/onboarding/locationsharing/LocationSharingScreen.kt"
        self.assertRegex(
            files[screen],
            r"Result = \{ allowed ->\s+onLocationSharingResponse\(allowed\)\s+onGoTo",
        )

    def test_history(self) -> None:
        """The history of the location is only on after the user turned it on."""
        files = self.read(self.edit(FLAVOR | PARTS | EMPTY))
        # Nothing is stored at the start, and that is not the same as false
        self.assertIn(
            "return localStorage().getBooleanOrNull(PREF_LOCATION_HISTORY_DISABLED) == false",
            files[f"{apply.COMMON}/common/data/prefs/PrefsRepositoryImpl.kt"],
        )

    def test_every_change_stops(self) -> None:
        """Each word that an edit needs gives an error with the name of its file."""
        word = re.compile(
            r'android:name="(?!\.?(?:location\.)?stays)[^"]+"|BuildConfig\.FLAVOR'
            r"|libs\.(?!stays)|aboutLibraries|FirebaseMessaging|sensor_name_location"
            r"|isAutomotive\(\)|provides\w+|notification_rate_limit"
            r"|Geocoder|onPermissionResult|mediaSession|PREF_LOCATION_HISTORY_DISABLED"
        )
        count = 0
        for name, text in FLAVOR.items():
            for match in word.finditer(text):
                count += 1
                changed = f"{text[: match.start()]}another{text[match.end() :]}"
                with self.subTest(name, word=match[0]):
                    tree = self.edit(FLAVOR | PARTS | EMPTY | {name: changed})
                    self.assertRegex(
                        "\n".join(tree.errors), rf"(?m)^{re.escape(name)}: exp"
                    )
        self.assertGreater(count, 40)

    def test_every_part_that_is_gone_stops(self) -> None:
        """Also when a whole file or folder is gone."""
        files = FLAVOR | PARTS | EMPTY
        for name in files:
            with self.subTest(name):
                rest = {key: text for key, text in files.items() if key != name}
                self.assertRegex("\n".join(self.edit(rest).errors), "this file is gone")


if __name__ == "__main__":
    unittest.main()
