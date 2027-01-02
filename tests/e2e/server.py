"""A real Power Pilot Core in a container, with one test user.

Needs Docker. Everything in it is made up and disappears after the test.
"""

import json
from pathlib import Path
import platform
import re
import secrets
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

# The version to test with. Raise it now and then, with the ones customers have
VERSION = "2026.12.4.5"
MACHINES = {"x86_64": "qemux86-64", "aarch64": "qemuarm-64", "arm64": "qemuarm-64"}
NAME = "power-pilot-android-test"
URL = "http://127.0.0.1:8123"
# The latitude and longitude of the house: the Grand-Place in Brussels
HOME = (50.8467, 4.3525)


class Server:
    """Power Pilot Core."""

    def __init__(self) -> None:
        """Make a user with a password for this run only."""
        self.token = ""
        self.user = "test"
        self.password = secrets.token_hex(8)

    def docker(self, *args: str) -> str:
        """Run docker and return what it prints."""
        return subprocess.run(
            ["docker", *args], check=True, stdout=subprocess.PIPE, text=True
        ).stdout

    def start(self) -> None:
        """Start the container and wait until it answers."""
        machine = MACHINES[platform.machine()]
        image = f"ghcr.io/powerlabs-be/{machine}-power-pilot-core:{VERSION}"
        self.stop()
        options = ("--detach", "--quiet", "--name", NAME, "--publish", "8123:8123")
        self.docker("run", *options, image)
        for _ in range(120):
            try:
                self.call("/api/onboarding")
                return
            except OSError:
                time.sleep(1)
        raise SystemExit("FAILED: Power Pilot Core does not answer")

    def pause(self) -> None:
        """Stop the server, but keep its log."""
        self.docker("stop", "--time", "30", NAME)

    def stop(self) -> None:
        """Remove the container with everything in it."""
        subprocess.run(
            ["docker", "rm", "--force", "--volumes", NAME],
            capture_output=True,
            check=False,
        )

    def call(self, path: str, data: dict | None = None, *, form: bool = False):
        """Send a request, a POST when there is data."""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        body = None
        if form:
            body = urllib.parse.urlencode(data).encode()
        elif data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(URL + path, body, headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    def onboard(self) -> None:
        """Do what the first start wizard does."""
        user = {"client_id": URL, "name": "Test", "username": self.user}
        user |= {"password": self.password, "language": "en"}
        code = self.call("/api/onboarding/users", user)["auth_code"]
        self.token = self.call(
            "/auth/token",
            {"grant_type": "authorization_code", "code": code, "client_id": URL},
            form=True,
        )["access_token"]
        self.call("/api/onboarding/core_config", {})
        self.call("/api/onboarding/analytics", {})
        self.call("/api/onboarding/integration", {"client_id": URL, "redirect_uri": URL})
        place = dict(zip(("latitude", "longitude"), HOME, strict=True))
        self.call("/api/services/homeassistant/set_location", place)
        # What a push server answers is only in the log, see notify()
        level = {"homeassistant.components.mobile_app.notify": "debug"}
        self.call("/api/services/logger/set_level", level)

    def entry(self) -> dict | None:
        """Return what the server stored about the phone, once it has registered."""
        file = "/config/.storage/core.config_entries"
        entries = json.loads(self.docker("exec", NAME, "cat", file))["data"]["entries"]
        found = [entry for entry in entries if entry["domain"] == "mobile_app"]
        return found[0] if found else None

    def phone(self) -> dict | None:
        """Return what the phone told the server about itself."""
        entry = self.entry()
        return entry and entry["data"]

    def connected(self) -> bool:
        """Return if the app keeps a connection open for notifications."""
        path = f"/api/diagnostics/config_entry/{self.entry()['entry_id']}"
        return self.call(path)["data"]["push"]["websocket_channel_connected"]

    def tracker(self) -> dict:
        """Return where the server thinks the phone is, with the coordinates."""
        found = [
            state
            for state in self.call("/api/states")
            if state["entity_id"].startswith("device_tracker.")
        ]
        if len(found) != 1:
            raise SystemExit(f"FAILED: one device_tracker expected: {found}")
        return found[0]

    def notify(self, title: str, message: str) -> str:
        """Send a notification to the phone, like an automation does.

        Return what went wrong, or nothing. When the app keeps a connection open, the
        server uses that one. If not, it goes to the push server. An automation does not
        see what that one answers: it is only in the log.
        """
        actions = [
            action
            for domain in self.call("/api/services")
            for action in domain["services"]
            if domain["domain"] == "notify" and action.startswith("mobile_app_")
        ]
        if len(actions) != 1:
            raise SystemExit(f"FAILED: one action for the phone expected: {actions}")
        text = {"title": title, "message": message}
        before = len(self.log())
        try:
            self.call(f"/api/services/notify/{actions[0]}", text)
        except urllib.error.HTTPError as err:
            return f"The server has no way to reach the phone: {err}"
        time.sleep(1)  # The log can be a bit later
        lines = self.log()[before:]
        return "\n".join(line for line in lines if "sending notification" in line)

    def log(self) -> list[str]:
        """Return the log, without the colors."""
        command = ["docker", "logs", NAME]
        output = subprocess.run(
            command, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ).stdout.decode(errors="replace")
        return re.sub(r"\x1b\[\d*m", "", output).splitlines()

    def save_log(self, folder: Path) -> None:
        """Save the log."""
        (folder / "core.txt").write_text("\n".join(self.log()), encoding="utf-8")
