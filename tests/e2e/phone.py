"""Use an Android phone or emulator like a person does: look, tap and type.

Only needs adb. What is on the screen comes from Android's own tool for testing,
the same information that a screen reader gets. So it also sees web pages.
"""

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import time
from xml.etree import ElementTree

SCREEN = "/data/local/tmp/screen.xml"
GOOGLE = "com.google.android.gms"  # Google Play services


@dataclass
class Item:
    """Something on the screen."""

    texts: list[str]
    x: int
    y: int


class Phone:
    """A phone with our app."""

    def __init__(self, app: str, name: str, folder: Path) -> None:
        """Screenshots and logs go to the folder. The name is the one below the icon."""
        self.app = app
        self.name = name
        self.folder = folder
        self.count = 0

    def adb(self, *args: str, timeout: int = 60) -> bytes:
        """Run adb and return what it prints."""
        return subprocess.run(
            ["adb", *args],
            capture_output=True,
            check=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        ).stdout

    def shell(self, command: str, timeout: int = 60) -> str:
        """Run a command on the phone."""
        return self.adb("shell", command, timeout=timeout).decode()

    def prepare(self, apk: Path) -> None:
        """Install the app as new, and remove what gets in the way of a test."""
        self.adb("wait-for-device")
        if self.app in self.shell("pm list packages"):
            self.adb("uninstall", self.app)
        if f"package:{GOOGLE}" in self.shell("pm list packages -d").split():
            self.google(on=True)  # After a test that stopped halfway
        self.adb("install", str(apk), timeout=300)
        for kind in ("window_animation", "transition_animation", "animator_duration"):
            self.shell(f"settings put global {kind}_scale 0")
        # Other apps can be slow on an emulator. A message about that covers ours.
        self.shell("settings put global hide_error_dialogs 1")
        # Or the screen goes off while the test waits for a notification
        self.shell("svc power stayon true")
        # Like the switch in the settings of Android, for all apps
        self.shell("cmd location set-location-enabled true")
        self.shell("cmd statusbar collapse")
        self.adb("logcat", "-G", "16M")
        self.adb("logcat", "-b", "all", "-c")

    def start(self) -> None:
        """Open the app with its icon."""
        icon = f"-c android.intent.category.LAUNCHER {self.app}"
        found = self.shell(f"cmd package resolve-activity --brief {icon}")
        self.shell(f"am start -W -n {found.split()[-1]}")

    def stop(self) -> None:
        """Stop the app until somebody opens it, like "Force stop" in the settings."""
        self.shell(f"am force-stop {self.app}")

    def close(self) -> None:
        """End the app in the background, like Android does when it needs the memory.

        Google can wake it up after this, and not after stop().
        """
        for _ in range(60):
            self.shell(f"am kill {self.app}")
            time.sleep(1)
            if not self.shell(f"pidof {self.app} || true").strip():
                return
        raise SystemExit("FAILED: the app does not close")

    def google(self, *, on: bool) -> None:
        """Switch Google Play services on or off. Off is like a phone without Google."""
        self.shell(f"pm {'enable' if on else 'disable-user --user 0'} {GOOGLE}")

    def items(self) -> list[Item]:
        """Return what is on the screen now, or nothing while it is moving."""
        try:
            self.shell(f"rm -f {SCREEN}; uiautomator dump {SCREEN}", timeout=30)
            tree = ElementTree.fromstring(self.adb("exec-out", "cat", SCREEN))
        except (subprocess.SubprocessError, ElementTree.ParseError):
            return []
        items = []
        for node in tree.iter("node"):
            left, top, right, bottom = map(int, re.findall(r"-?\d+", node.get("bounds")))
            texts = [node.get(name) for name in ("text", "content-desc", "hint")]
            texts = [text for text in texts if text]
            items.append(Item(texts, (left + right) // 2, (top + bottom) // 2))
        return self.without_hang(items)

    def without_hang(self, items: list[Item]) -> list[Item]:
        """Tap away the message that another app hangs, a slow emulator has those.

        One about our own app stays, and check_running() stops the test.
        """
        texts = {text: item for item in items for text in item.texts}
        hangs = [text for text in texts if text.endswith("isn't responding")]
        if not hangs or "Wait" not in texts or hangs[0].startswith(self.name):
            return items
        print(f"note  tapped away: {hangs[0]}", flush=True)
        self.shell(f"input tap {texts['Wait'].x} {texts['Wait'].y}")
        return []

    def find(self, pattern: str) -> Item | None:
        """Return the first item with a text, upper and lower case are the same."""
        for item in self.items():
            if any(re.fullmatch(pattern, text, re.I | re.S) for text in item.texts):
                return item
        return None

    def wait(self, pattern: str, seconds: int = 60) -> Item:
        """Wait for a text."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if item := self.find(pattern):
                return item
            self.check_running()
            time.sleep(1)
        raise SystemExit(f"FAILED: no '{pattern}' on the screen after {seconds} s")

    def tap(self, pattern: str, then: str, seconds: int = 60) -> None:
        """Tap on a text until another one appears. A busy phone can miss a tap."""
        end = time.monotonic() + seconds
        self.wait(pattern, seconds)
        while time.monotonic() < end:
            if item := self.find(pattern):
                self.shell(f"input tap {item.x} {item.y}")
            for _ in range(5):
                time.sleep(1)
                if self.find(then):
                    return
            self.check_running()
        raise SystemExit(f"FAILED: '{pattern}' did not lead to '{then}'")

    def fill(self, pattern: str, text: str) -> None:
        """Type in a field. Only for text without spaces and quotes."""
        item = self.wait(pattern)
        self.shell(f"input tap {item.x} {item.y}")
        time.sleep(2)
        self.shell(f"input text '{text}'")
        time.sleep(1)
        # The keyboard can cover the next button
        if "mInputShown=true" in self.shell("dumpsys input_method"):
            self.key("BACK")
            time.sleep(1)

    def key(self, name: str) -> None:
        """Press a key, such as ENTER or BACK."""
        self.shell(f"input keyevent KEYCODE_{name}")

    def move(self, latitude: float, longitude: float) -> None:
        """Put the phone in another place, for the GPS of an emulator."""
        answer = self.adb("emu", "geo", "fix", str(longitude), str(latitude))
        if b"KO" in answer:
            raise SystemExit(f"FAILED: the emulator can't move: {answer.decode()}")

    def may(self, permission: str) -> bool:
        """Return if the app has a permission that Android asks for."""
        granted = f"android.permission.{permission}: granted=true"
        return granted in self.shell(f"dumpsys package {self.app}")

    def in_background(self) -> bool:
        """Return if another app is on the screen."""
        focus = re.findall(r"mCurrentFocus=Window\{.*", self.shell("dumpsys window"))
        return bool(focus) and self.app not in " ".join(focus)

    def scroll(self) -> None:
        """Scroll down, about half of the screen."""
        width, height = map(
            int, re.findall(r"(\d+)x(\d+)", self.shell("wm size"))[-1]
        )
        x = width // 2
        self.shell(f"input swipe {x} {height * 3 // 4} {x} {height // 4} 600")
        time.sleep(1)

    def picture(self, name: str) -> list[str]:
        """Save the screen as a picture and as text, return its texts."""
        self.count += 1
        file = self.folder / f"{self.count:02}-{name}"
        file.with_suffix(".png").write_bytes(self.adb("exec-out", "screencap", "-p"))
        for _ in range(10):
            if texts := [text for item in self.items() for text in item.texts]:
                break
        file.with_suffix(".txt").write_text("\n".join(texts) + "\n", encoding="utf-8")
        return texts

    def check_running(self) -> None:
        """Stop when the app has crashed or hangs."""
        crashes = self.adb("logcat", "-b", "crash", "-d").decode(errors="replace")
        system = self.adb("logcat", "-b", "system", "-d").decode(errors="replace")
        if self.app in crashes or f"ANR in {self.app}" in system:
            raise SystemExit(f"FAILED: the app crashed or hangs\n{crashes[-4000:]}")

    def notifications(self) -> str:
        """Return all notifications on the phone, with their texts."""
        return self.shell("dumpsys notification --noredact")

    def from_google(self) -> int:
        """Return how many notifications Google gave to the app, from its log."""
        log = self.shell("logcat -d -s FirebaseCloudMessagingService")
        return log.count("From: ")

    def location_questions(self) -> int:
        """Return how often the app was asked for its location, from its log."""
        line = "MessagingManager.*: Request location update"
        return int(self.shell(f"logcat -d | grep -c '{line}' || true"))

    def why_no_token(self) -> str:
        """Return what the app logged about its push token."""
        names = re.compile(
            "FirebaseMessaging|Firebase-Inst|FullApplicationModule|GooglePlayServicesUtil"
        )
        log = self.adb("logcat", "-d").decode(errors="replace").splitlines()
        lines = [line for line in log if names.search(line) and "\tat " not in line]
        return "\n".join(lines[-30:])

    def save_log(self) -> None:
        """Save the log of Android, and what it knows about the app and the location."""
        for name, command in (
            ("logcat", "logcat -b all -d"),
            ("app", f"dumpsys package {self.app}"),
            ("location", "dumpsys location"),
            ("google", f"dumpsys activity service {GOOGLE}/.gcm.GcmService"),
        ):
            output = self.adb("shell", command, timeout=120)
            (self.folder / f"{name}.txt").write_bytes(output)
