#!/usr/bin/env python3
"""Look for a new stable release of the official app, and try our layer on it.

check_upstream.py [version]    the newest stable one by default

Prints the text for an issue when it is not the version in pins.json, and nothing
otherwise. The first line is the title. Changes nothing here: it works in a copy.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
# This address never gives a beta
LATEST = "https://api.github.com/repos/home-assistant/android/releases/latest"
PAGE = "https://github.com/home-assistant/android/releases/tag"
README = (
    "https://github.com/PowerLabs-be/power-pilot-android"
    "#follow-a-new-version-of-the-official-app"
)


def latest() -> str:
    """Return the newest stable version."""
    headers = {}
    # Without a login GitHub answers a few times per hour, to all users of the
    # computer that runs this
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(LATEST, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)["tag_name"]


def try_layer(version: str) -> tuple[str, str]:
    """Return the step that failed, or nothing, and what the scripts said."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "layer"
        ignore = shutil.ignore_patterns(".git", "work", "out", "__pycache__")
        shutil.copytree(ROOT, copy, ignore=ignore)
        output = ""
        for step in (
            ("fetch.py", "--pin", version),
            ("fetch.py", "work/app"),
            ("apply.py", "work/app"),
            ("gate.py", "source", "work/app"),
        ):
            result = subprocess.run(
                [sys.executable, f"transform/{step[0]}", *step[1:]],
                check=False,
                cwd=copy,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            output += result.stdout
            if result.returncode and step[0] == "fetch.py":
                # Nothing to do for us. The next run tries it again
                raise SystemExit(f"Can't get {version}:\n{output}")
            if result.returncode:
                return f"transform/{step[0]}", output
    return "", output


def describe(version: str, now: str, failed: str, output: str) -> str:
    """Return the title and the text of the issue."""
    result = (
        f"**Something has to change first: `{failed}` stopped.** The end of the log "
        "below says where."
        if failed
        else "**Our layer fits on it.** The app is not built yet, the pull request "
        "does that."
    )
    # GitHub refuses an issue that is too long
    end = "\n".join(output.strip().splitlines()[-60:])[-20_000:]
    return "\n".join(
        [
            f"New: Home Assistant for Android {version}",
            f"We use {now}. [Release notes]({PAGE}/{version})",
            "",
            result,
            "",
            f"What to do: [Follow a new version of the official app]({README}).",
            "",
            "```",
            end,
            "```",
        ]
    )


def main(version: str = "") -> None:
    """Print the text, if there is something new."""
    now = json.loads((ROOT / "pins.json").read_text("utf-8"))["upstream"]
    version = version or latest()
    if version != now:
        print(describe(version, now, *try_layer(version)))


if __name__ == "__main__":
    main(*sys.argv[1:])
