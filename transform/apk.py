"""Read a finished Android app. gate.py decides what is wrong with it.

Needs aapt2 from the Android build tools for the texts and the manifest. The
code, the images and the signature are read here, without other tools.
"""

from collections.abc import Iterator
from pathlib import Path
import re
import struct
import subprocess
import zipfile

# How Android stores the two newer kinds of signature
_SIGNATURES = (0x7109871A, 0xF05368C0)


class Apk:
    """One .apk file."""

    def __init__(self, path: Path, aapt2: str) -> None:
        """Open it."""
        self.path = path
        self.aapt2 = aapt2
        self.zip = zipfile.ZipFile(path)

    def _dump(self, *command: str) -> str:
        """Run aapt2."""
        return subprocess.run(
            [self.aapt2, "dump", *command, str(self.path)],
            capture_output=True,
            check=True,
            encoding="utf-8",
        ).stdout

    def badging(self) -> str:
        """Return the summary that a store makes: id, version, permissions."""
        return self._dump("badging")

    def manifest(self) -> list[tuple[str, dict[str, str]]]:
        """Return all elements of the manifest with their attributes."""
        elements = []
        for line in self._dump("xmltree", "--file", "AndroidManifest.xml").splitlines():
            if match := re.match(r"\s*E: (\S+)", line):
                elements.append((match[1], {}))
            # A: http://schemas.android.com/apk/res/android:name(0x1)="x" (Raw: "x")
            elif match := re.match(
                r'\s*A: (?:\S+/)?(?:\w+:)?(\w+)(?:\(\w+\))?=(?:"(.*?)" \(Raw|(\S+))',
                line,
            ):
                elements[-1][1][match[1]] = match[3] if match[2] is None else match[2]
        return elements

    def resources(self) -> Iterator[tuple[str, str, str]]:
        """Yield every resource: type/name, language or other condition, value."""
        name = config = None
        value: list[str] = []
        for line in self._dump("resources").splitlines():
            resource = re.match(r"    resource 0x\w+ (\S+)", line)
            variant = re.match(r"      \(([^)]*)\) (.*)", line)
            other = re.match(r"  type |Package |Binary ", line)
            if resource or variant or other:
                if config is not None:
                    yield name, config, "\n".join(value)
                config = None
            if resource:
                name = resource[1]
            elif variant:
                config, value = variant[1], [variant[2]]
            elif config is not None:
                value.append(line)
        if config is not None:
            yield name, config, "\n".join(value)

    def code_strings(self) -> set[str]:
        """Return every string in the compiled code."""
        return {
            text
            for name in self.zip.namelist()
            if re.fullmatch(r"classes\d*\.dex", name)
            for text in dex_strings(self.zip.read(name))
        }

    def certificates(self) -> list[bytes]:
        """Return the certificates that the app is signed with."""
        data = self.path.read_bytes()
        end = data.rfind(b"PK\x05\x06")  # The end of every zip file
        (directory,) = struct.unpack_from("<I", data, end + 16)
        if data[directory - 16 : directory] != b"APK Sig Block 42":
            return []
        (size,) = struct.unpack_from("<Q", data, directory - 24)
        at = directory - size
        found = []
        while at < directory - 24:
            length, kind = struct.unpack_from("<QI", data, at)
            if kind in _SIGNATURES:
                # Every part starts with its length: signers, signer, signed data.
                # In there come the digests, and then the certificates.
                for signer in _parts(_parts(data[at + 12 : at + 8 + length])[0]):
                    _, certificates, *_ = _parts(_parts(signer)[0])
                    found += _parts(certificates)
            at += 8 + length
        return found


def _parts(data: bytes) -> list[bytes]:
    """Split a block in which every part starts with its length."""
    parts = []
    at = 0
    while at + 4 <= len(data):
        (length,) = struct.unpack_from("<I", data, at)
        parts.append(data[at + 4 : at + 4 + length])
        at += 4 + length
    return parts


def dex_strings(data: bytes) -> Iterator[str]:
    """Yield the strings of one file with compiled code."""
    count, table = struct.unpack_from("<II", data, 0x38)
    for start in struct.unpack_from(f"<{count}I", data, table):
        # First the length, in bytes that have the highest bit on until the last
        while data[start] & 0x80:
            start += 1
        end = data.index(b"\0", start + 1)
        yield data[start + 1 : end].decode("utf-8", "replace")
