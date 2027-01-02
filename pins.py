#!/usr/bin/env python3
"""Read pins.json for the scripts and the workflows.

pins.py <field>     one value, e.g. upstream, commit, version, version_code,
                    application_id, app_name, push_url, rate_limit_url
pins.py github      all of them as key=value, for GITHUB_OUTPUT

The name and the id of the product are only in pins.json. The two values that
start with test_ are added to them: make both empty for the real app.
"""

import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

FILE = Path(__file__).parent / "pins.json"


def read(file: Path = FILE) -> dict:
    """Return the values of pins.json, and what follows from them."""
    pins = json.loads(file.read_text("utf-8"))
    if not 1 <= pins["rebuild"] <= 9:
        # A tenth one would get the version code of the next release
        raise SystemExit("pins.json: rebuild must be a number from 1 to 9")
    # Names that end in .invalid never exist. So it is a placeholder, until we have a
    # server that passes notifications on
    push, limit = (
        not urlsplit(pins[name]).netloc.endswith(".invalid")
        for name in ("push_url", "rate_limit_url")
    )
    if push != limit:
        raise SystemExit("pins.json: fill in both push_url and rate_limit_url, or none")
    return {
        "upstream": pins["upstream"],
        "commit": pins["commit"],
        "version": f"{pins['upstream']}-pp{pins['rebuild']}",
        # The last digit is free, for a watch app or one for cars
        "version_code": pins["upstream_version_code"] * 100 + pins["rebuild"] * 10,
        "application_id": pins["application_id"] + pins["test_id_suffix"],
        # Under the icon. The texts in the app have the name without the suffix
        "app_name": pins["name"] + pins["test_name_suffix"],
        "name": pins["name"],
        "site_url": pins["site_url"],
        "push": push,
        "push_url": pins["push_url"],
        "rate_limit_url": pins["rate_limit_url"],
        # Of other apps. True is only possible for an app that comes from the store
        "read_notifications": pins["read_notifications"],
    }


def main(what: str = "") -> None:
    """Print one value, or all."""
    values = read()
    if what == "github":
        for key, value in values.items():
            print(f"{key}={value}")
    elif what in values:
        print(values[what])
    else:
        raise SystemExit(f"{__doc__}\nFields: {', '.join(values)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
