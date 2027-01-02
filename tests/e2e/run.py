#!/usr/bin/env python3
"""Use the app on a phone like a new customer, with a real Power Pilot Core.

run.py <file.apk> [folder]    the screenshots and logs go to the folder, or to
                              out/e2e

Needs Docker, adb, the internet and one running emulator with Google Play services.
Port 8123 of this computer has to be free. The app on the emulator is removed first.

About five notifications go through our real push server and Google. Stops at the
first thing that is wrong: a crash, a step that does not lead to the next one, a
notification that does not arrive, or the name Home Assistant on the screen.
"""

from collections.abc import Callable
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request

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
    # Now the app asks Google for its push token, that can take a while the first time
    phone.tap("Save", "Got it", 180)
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


def check_push_server() -> None:
    """Our push server answers. It can need some seconds to start."""
    problem = ""

    def answers() -> bool:
        nonlocal problem
        # Every real push token has a colon too
        data = json.dumps({"push_token": "made-up:token"}).encode()
        headers = {"Content-Type": "application/json"}
        request = urllib.request.Request(PINS["rate_limit_url"], data, headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                answer = response.read()
            return json.loads(answer)["rateLimits"]["remaining"] > 0
        except (OSError, ValueError, KeyError) as err:
            problem = f"{PINS['rate_limit_url']}: {err!r}"
            return False

    wait_for("our push server answers", answers, 60, lambda: problem)


def check_registration(phone: Phone, server: Server) -> None:
    """The server knows the phone under our name, and how to reach it through Google."""
    wait_for("the phone is a device on the server", server.phone)
    data = server.phone()
    for key, expected in (("app_id", "application_id"), ("app_name", "name")):
        check(f"{key} is {PINS[expected]}", data[key] == PINS[expected], data[key])
    check(f"app_version has {PINS['version']}", PINS["version"] in data["app_version"])
    wait_for_token(phone, server)
    address = server.phone()["app_data"]["push_url"]
    check("notifications go to our push server", address == PINS["push_url"], address)


def wait_for_token(phone: Phone, server: Server) -> None:
    """Wait until Google gave the app a push token, and the server knows it.

    This can fail while Google Play services still set up a new emulator. The app only
    asks for it again when it starts.
    """
    for attempt in range(4):
        if attempt:
            print("note  no push token yet, so open the app again", flush=True)
            phone.stop()
            phone.start()
            phone.wait("Overview", 120)
        end = time.monotonic() + 45
        while time.monotonic() < end:
            # Never print the token. Who has it can send notifications to the phone
            if server.phone()["app_data"].get("push_token"):
                print("ok    Google gave the app a push token", flush=True)
                return
            time.sleep(2)
    raise SystemExit(f"FAILED: the app has no push token\n{phone.why_no_token()}")


def send(server: Server, title: str, message: str) -> None:
    """Send a notification, and stop when our push server or Google refuses it."""
    for pause in (5, 20, 0):
        if not (problem := server.notify(title, message)):
            return
        print(f"note  {problem}", flush=True)
        time.sleep(pause)
    raise SystemExit("FAILED: our push server or Google does not take a notification")


def deliver(
    phone: Phone,
    server: Server,
    message: tuple[str, str],
    arrived: Callable[[], bool],
    how: str,
) -> None:
    """Send a title and a text, and wait until they have arrived on the phone."""
    before = phone.from_google()
    send(server, *message)
    print("ok    our push server and Google take a notification", flush=True)

    def here() -> bool:
        phone.check_running()
        return arrived()

    def where() -> str:
        if phone.from_google() > before:
            return "- the app got it from Google, but does nothing with it"
        return "- Google took it, but the app did not get it"

    wait_for(f"it arrives on the phone, {how}", here, 180, where)


def show(phone: Phone, server: Server, how: str) -> str:
    """Send a notification and wait until the phone shows it. Return its title."""
    title = f"Test {int(time.time())}"
    deliver(
        phone,
        server,
        (title, "The door is open"),
        lambda: title in phone.notifications(),
        how,
    )
    return title


def check_push(phone: Phone, server: Server) -> None:
    """Notifications arrive through our push server and Google.

    There is no other way, because the app keeps no connection open. First the app is
    in the background. Then it has ended, and Google has to wake it up.
    """
    check("the app keeps no connection open", not server.connected())
    phone.key("HOME")
    wait_for("the app is in the background", phone.in_background)
    show(phone, server, "with the app in the background")
    phone.close()
    title = show(phone, server, "with the app closed")
    # An automation can ask for the location like this. Here it only proves that the app
    # gets the question, see wait_for_place()
    before = phone.location_questions()
    deliver(
        phone,
        server,
        ("", "request_location_update"),
        lambda: phone.location_questions() > before,
        "as a command, and nobody has opened the app",
    )
    check("the app is still in the background", phone.in_background())
    check("the app still keeps no connection open", not server.connected())
    phone.shell("cmd statusbar expand-notifications")
    phone.wait(title)
    look(phone, "notification")
    phone.shell("cmd statusbar collapse")


def wait_for_place(
    phone: Phone,
    server: Server,
    place: tuple[float, float],
    state: str,
    listens: float = 0,
) -> float:
    """Put the phone in a place, and ask the app where it is until the server knows it.

    The app has to be on the screen. When it is not, the services of Google only look at
    Wi-Fi and mobile networks, and an emulator has no location from those. So this does
    not prove that the server gets the location while the app is closed. And it does not
    prove that Android notices by itself that somebody left.

    The app listens to this question at most once a minute, and it goes through our
    push server. So ask it a few times at most, and not before the time `listens`.
    Return when the app listens again.
    """

    def known() -> bool:
        # An emulator can miss the move while no app uses the GPS
        phone.move(*place)
        tracker = server.tracker()
        found = [tracker["attributes"].get(key) for key in ("latitude", "longitude")]
        return (
            tracker["state"] == state
            and None not in found
            # About a kilometer
            and all(abs(a - b) < 0.01 for a, b in zip(found, place, strict=True))
        )

    before = phone.from_google()
    time.sleep(max(0, listens - time.monotonic()))
    for count in range(1, 4):
        phone.move(*place)
        send(server, "", "request_location_update")
        end = time.monotonic() + 75
        while time.monotonic() < end:
            if known():
                print(f"ok    the server says {state}, at {place}", flush=True)
                return time.monotonic() + 65
            time.sleep(2)
        arrived = phone.from_google() - before
        print(f"note  asked {count}x, the app got it {arrived}x", flush=True)
    raise SystemExit(f"FAILED: not {state} at {place}, but {server.tracker()}")


def check_without_google(phone: Phone, server: Server) -> None:
    """Without Google, the app keeps a connection open, and nobody has to choose that.

    The official app has another flavor for such a phone.
    """
    phone.stop()
    phone.google(on=False)
    phone.start()
    phone.wait("Overview", 120)
    wait_for("without Google, the app opens a connection", server.connected, 120)
    wait_for(
        "without Google, the app has no push token",
        lambda: "push_token" not in server.phone()["app_data"],
    )
    check_connection(phone, server)
    look(phone, "without-google")
    phone.stop()
    phone.google(on=True)
    phone.start()
    phone.wait("Overview", 120)
    # The settings only show the daily maximum of an app with a token
    wait_for_token(phone, server)


def check_connection(phone: Phone, server: Server) -> None:
    """A notification arrives over the connection that the app keeps open."""
    title = f"Test {int(time.time())}"
    before = phone.from_google()
    send(server, title, "The door is open")
    wait_for("a notification arrives", lambda: title in phone.notifications())
    check("it did not go through Google", phone.from_google() == before)


def switch_connection_on(phone: Phone, server: Server) -> None:
    """Somebody can choose to keep a connection open, also with Google."""
    check("with Google, the app keeps no connection open", not server.connected())
    phone.tap("Home", "Device registration")
    for _ in range(5):
        phone.scroll()
        if phone.find("Persistent connection"):
            break
    look(phone, "server-settings")
    phone.tap("Persistent connection", "Always")
    end = time.monotonic() + 90
    while not server.connected():
        if time.monotonic() > end:
            raise SystemExit("FAILED: 'Always' does not open a connection")
        item = phone.wait("Always")
        phone.shell(f"input tap {item.x} {item.y}")
        time.sleep(10)
    print("ok    the app opens a connection after 'Always'", flush=True)
    look(phone, "connection")
    check_connection(phone, server)
    phone.key("BACK")
    phone.wait("Device registration|Other settings")
    phone.key("BACK")
    phone.wait("Servers & devices")


def check_settings(phone: Phone, server: Server) -> None:
    """Open the settings of the app and look at all of them."""
    phone.tap("Sidebar toggle", "Settings")
    look(phone, "sidebar")
    phone.tap("Settings", "Companion app.*")
    look(phone, "settings")
    phone.tap("Companion app.*", "Servers & devices")
    texts = look(phone, "app-settings")
    switch_connection_on(phone, server)
    seen = set(texts)
    for page in range(2, 21):
        phone.scroll()
        before, texts = texts, look(phone, f"app-settings-{page}")
        seen.update(texts)
        if texts == before:
            break
    else:
        raise SystemExit("FAILED: the settings of the app do not end")
    # Only there when our push server answers the app
    limit = "Notification rate limit"
    check("the app shows how many notifications are left today", limit in seen)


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
        check_push_server()
        server.start()
        server.onboard()
        phone.prepare(Path(apk))
        log_in(phone, server)
        check_registration(phone, server)
        allowed = phone.may("ACCESS_BACKGROUND_LOCATION")
        check("the app may always use the location", allowed)
        listens = wait_for_place(phone, server, HOME, "home")
        wait_for_place(phone, server, AWAY, "not_home", listens)
        check_push(phone, server)
        check_without_google(phone, server)
        check_settings(phone, server)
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
