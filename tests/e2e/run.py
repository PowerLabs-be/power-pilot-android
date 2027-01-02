#!/usr/bin/env python3
"""Use the app on a phone like a new customer, with a real Power Pilot Core.

run.py <file.apk> [folder]    the screenshots and logs go to the folder, or to
                              out/e2e

Needs Docker, adb and one running emulator, with port 8123 of this computer free.
The app on the emulator is removed first. Stops at the first thing that is wrong:
a crash, a step that does not lead to the next one, or the name Home Assistant on
the screen.
"""

from collections.abc import Callable
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]

from phone import Phone
import pins
from server import HOME, Server

PINS = pins.read()
NAME = PINS["name"]
ADDRESS = "http://10.0.2.2:8123"  # this computer, seen from the emulator
AWAY = (51.2203, 4.4015)  # The cathedral of Antwerp, 41 km from HOME
# Small letters without a space are an address or an id, such as homeassistant.local
OLD_NAMES = re.compile(
    r"HomeAssistant|(?i:home[\s-]+assistant|casita|nabu\s*casa|open\s*home)"
)
# The old name may be in these texts
ALLOWED = (
    # The welcome says what we are based on
    "based on Home Assistant, the open source home automation",
)


def check(what: str, condition: object, detail: object = "") -> None:
    """Stop at the first thing that is wrong."""
    if not condition:
        raise SystemExit(f"FAILED: {what} {detail}")
    print(f"ok    {what}", flush=True)


def wait_for(
    what: str,
    condition: Callable[[], object],
    seconds: int = 60,
    detail: Callable[[], object] = lambda: "",
) -> None:
    """Ask until the answer is yes."""
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise SystemExit(f"FAILED: not within {seconds} s: {what} {detail()}")
        time.sleep(2)
    print(f"ok    {what}", flush=True)


def look(phone: Phone, name: str) -> list[str]:
    """Save what is on the screen, and check it for the old name."""
    texts = phone.picture(name)
    phone.check_running()
    found = []
    for text in texts:
        for allowed in ALLOWED:
            text = text.replace(allowed, "")
        if OLD_NAMES.search(text):
            found.append(text)
    if not texts or found:
        raise SystemExit(f"FAILED: the screen '{name}' shows {found or 'nothing'}")
    print(f"ok    screen '{name}'", flush=True)
    return texts


def allow(phone: Phone, then: str, seconds: int = 180) -> None:
    """Say yes to every question of Android, until a text of the app appears.

    Android decides which questions it asks, and in which order.
    """
    always = "Allow all the time"
    count = 0
    end = time.monotonic() + seconds
    while not phone.find(then):
        if time.monotonic() > end:
            raise SystemExit(f"FAILED: no '{then}' after {count} questions of Android")
        if item := phone.find(f"While using the app|{always}|Allow"):
            count += 1
            look(phone, f"question-{count}")
            phone.shell(f"input tap {item.x} {item.y}")
            time.sleep(2)
            # This one is a page of the settings. It has no button to close it
            if (
                always in item.texts
                and phone.may("ACCESS_BACKGROUND_LOCATION")
                and phone.find(always)
            ):
                phone.key("BACK")
        phone.check_running()
        time.sleep(1)


def log_in(phone: Phone, server: Server) -> None:
    """Go from the first start to the dashboard."""
    connect = f"Connect to my {NAME} server".replace(" ", r"\s")
    phone.start()
    phone.wait(connect)
    look(phone, "welcome")
    phone.tap(connect, "Enter address manually")
    look(phone, "search")
    phone.tap("Enter address manually", "http://.*")
    phone.fill("http://.*", ADDRESS)
    phone.wait(re.escape(ADDRESS))
    look(phone, "address")
    phone.tap("Connect", "Username.*", 120)
    look(phone, "login")
    phone.fill("Username.*", server.user)
    phone.fill("Password.*", server.password)
    phone.key("ENTER")
    phone.wait("How would you like to name this device.*", 120)
    look(phone, "device")
    phone.tap("Save", "Got it")
    look(phone, "local")
    phone.tap("Got it", "Share my location")
    look(phone, "location")
    phone.tap("Share my location", "While using the app|Allow")
    allow(phone, "Less secure.*")
    look(phone, "security")
    phone.tap("Less secure.*", "Next")
    phone.tap("Next", "Allow notifications")
    look(phone, "notifications")
    phone.tap("Allow notifications", "Allow")
    phone.tap("Allow", "Overview", 120)
    look(phone, "dashboard")


def check_registration(server: Server) -> None:
    """The server knows the phone under our name, without an address for push."""
    wait_for("the phone is a device on the server", server.phone)
    data = server.phone()
    for key, expected in (("app_id", "application_id"), ("app_name", "name")):
        check(f"{key} is {PINS[expected]}", data[key] == PINS[expected], data[key])
    check(f"app_version has {PINS['version']}", PINS["version"] in data["app_version"])
    check("it asks for an open connection", data["app_data"]["push_websocket_channel"])
    # With an address here, the server sends the texts of notifications to it
    check("no address for push", "push_url" not in data["app_data"], data["app_data"])


def check_notification(phone: Phone, server: Server) -> None:
    """A notification arrives over the connection that the app keeps open."""
    title = f"Test {int(time.time())}"
    wait_for("the phone listens", lambda: server.notify(title, "The door is open"))
    wait_for("a notification arrives", lambda: title in phone.notifications())
    phone.shell("cmd statusbar expand-notifications")
    phone.wait(title)
    look(phone, "notification")
    phone.shell("cmd statusbar collapse")


def check_location(phone: Phone, server: Server) -> None:
    """The server knows where the phone is, also when the app is not on the screen.

    The test asks the app for it with a notification, like an automation can do. So
    it proves that the app gets the location from Google's services and sends it while
    it is in the background, and that the server sees that somebody left. It does not
    prove that Android notices that by itself: an emulator does not move, and on a
    real phone that can take minutes.
    """
    allowed = phone.may("ACCESS_BACKGROUND_LOCATION")
    check("the app may always use the location", allowed)
    wait_for_place(phone, server, HOME, "home")
    phone.key("HOME")
    wait_for("the app is in the background", phone.in_background)
    wait_for_place(phone, server, AWAY, "not_home")
    check("the app is still in the background", phone.in_background())
    phone.start()
    phone.wait("Overview", 120)


def wait_for_place(
    phone: Phone, server: Server, place: tuple[float, float], state: str
) -> None:
    """Put the phone in a place, and wait until the server knows it."""

    def known() -> bool:
        # An emulator can miss the move while no app uses the GPS, and the app listens
        # to the command at most once a minute. So repeat both
        phone.move(*place)
        server.notify("", "request_location_update")
        tracker = server.tracker()
        found = [tracker["attributes"].get(key) for key in ("latitude", "longitude")]
        return (
            tracker["state"] == state
            and None not in found
            # About a kilometer
            and all(abs(a - b) < 0.01 for a, b in zip(found, place, strict=True))
        )

    wait_for(f"the server says {state}, at {place}", known, 180, server.tracker)


def check_settings(phone: Phone) -> None:
    """Open the settings of the app and look at all of them."""
    phone.tap("Sidebar toggle", "Settings")
    look(phone, "sidebar")
    phone.tap("Settings", "Companion app.*")
    look(phone, "settings")
    phone.tap("Companion app.*", "Servers & devices")
    texts = look(phone, "app-settings")
    for page in range(2, 21):
        phone.scroll()
        before, texts = texts, look(phone, f"app-settings-{page}")
        if texts == before:
            return
    raise SystemExit("FAILED: the settings of the app do not end")


def check_next_start(phone: Phone, server: Server) -> None:
    """The app stays logged in, and says it when the server is gone."""
    phone.stop()
    phone.start()
    phone.wait("Overview", 120)
    look(phone, "second-start")
    phone.stop()
    server.pause()
    phone.start()
    phone.wait(f"Unable to connect to {NAME}.*".replace(" ", r"\s"), 120)
    look(phone, "no-server")


def main(apk: str, folder: str = str(ROOT / "out/e2e")) -> None:
    """Run the test."""
    shutil.rmtree(folder, ignore_errors=True)
    Path(folder).mkdir(parents=True)
    phone = Phone(PINS["application_id"], NAME, Path(folder))
    server = Server()
    try:
        server.start()
        server.onboard()
        phone.prepare(Path(apk))
        log_in(phone, server)
        check_registration(server)
        check_notification(phone, server)
        check_location(phone, server)
        check_settings(phone)
        check_next_start(phone, server)
    finally:
        # What went wrong is on the last picture
        for save in (
            lambda: phone.picture("end"),
            phone.save_log,
            lambda: server.save_log(Path(folder)),
        ):
            try:
                save()
            except (OSError, subprocess.SubprocessError) as err:
                print(f"note: {err}")
        server.stop()
    print("ALL PASSED")


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
