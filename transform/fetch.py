"""Get the source of the official app, exactly as pinned in pins.json.

fetch.py <dir>             clone the tag to <dir> and add the translations
fetch.py --pin <version>   write another release to pins.json

Home Assistant keeps its translations in a service for translators. We have no
account there, but every release on GitHub has them as strings.zip.
"""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).parent.parent))

import pins

REPOSITORY = "https://github.com/home-assistant/android"
STRINGS = re.compile(r"common/src/main/res/values-[\w+-]+/strings\.xml")
LOCALES = "app/src/main/res/xml/locales_config.xml"


def download(version: str, name: str) -> bytes:
    """Return one file of a release."""
    url = f"{REPOSITORY}/releases/download/{version}/{name}"
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310
        return response.read()


def verify(name: str, data: bytes, expected: str) -> bytes:
    """Return the data, or stop when it is not what a person has pinned."""
    if (found := hashlib.sha256(data).hexdigest()) != expected:
        raise SystemExit(f"{name}: SHA-256 is {found}, pins.json has {expected}")
    return data


def unpack(archive: Path, target: Path) -> int:
    """Put the translations in place, return how many languages there are."""
    count = 0
    with zipfile.ZipFile(archive) as file:
        for name in file.namelist():
            # English is in the repository. Anything else does not belong here.
            if name.endswith("/") or name == "common/src/main/res/values/strings.xml":
                continue
            if not STRINGS.fullmatch(name):
                raise SystemExit(f"strings.zip: unexpected file {name}")
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file.read(name))
            count += 1
    return count


def fetch(target: Path) -> None:
    """Clone the tag and add the translations."""
    pinned = json.loads(pins.FILE.read_text("utf-8"))
    version = pinned["upstream"]
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty")
    subprocess.run(
        ["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1"]
        + ["--branch", version, REPOSITORY, str(target)],
        check=True,
    )
    commit = subprocess.run(
        ["git", "-C", str(target), "rev-parse", "HEAD"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    if commit != pinned["commit"]:
        raise SystemExit(f"tag {version} is {commit}, pins.json has {pinned['commit']}")
    files = {
        name: verify(name, download(version, name), expected)
        for name, expected in pinned["sha256"].items()
    }
    if int(files["version_code.txt"]) != pinned["upstream_version_code"]:
        raise SystemExit("version_code.txt and pins.json have another version code")
    (target / LOCALES).write_bytes(files["locales_config.xml"])
    archive = target / "strings.zip"  # Git ignores this name
    archive.write_bytes(files["strings.zip"])
    languages = unpack(archive, target)
    print(f"fetched {version} ({commit[:12]}) with {languages} translations")


def pin(version: str) -> None:
    """Write another release to pins.json, as our first build of it."""
    refs = subprocess.run(
        ["git", "ls-remote", REPOSITORY, f"refs/tags/{version}*"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    tags = {name: commit for commit, name in map(str.split, refs.splitlines())}
    # An annotated tag has a second line with the commit
    tag = f"refs/tags/{version}"
    commit = tags.get(tag + "^{}", tags.get(tag))
    if not commit:
        raise SystemExit(f"{REPOSITORY} has no tag {version}")
    pinned = json.loads(pins.FILE.read_text("utf-8"))
    files = {name: download(version, name) for name in pinned["sha256"]}
    pinned.update(
        upstream=version,
        rebuild=1,
        commit=commit,
        upstream_version_code=int(files["version_code.txt"]),
        sha256={name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    )
    pins.FILE.write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
    print(f"pinned {version} ({commit[:12]})")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--pin":
        pin(sys.argv[2])
    elif len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        fetch(Path(sys.argv[1]))
    else:
        raise SystemExit(__doc__)
