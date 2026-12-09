"""Set the MDQC version everywhere it is written down.

    python scripts/set_version.py 1.4.0      # a release
    python scripts/set_version.py 1.4.0rc1   # a test build

The version is PEP 440 (1.4.0, 1.4.0rc1), and the git tag is "v" plus the
version, exactly (v1.4.0, v1.4.0rc1); the release job refuses a tag that
doesn't match.

Two kinds of place hold the version:

- BUILD places (pyproject.toml, scripts/install.ps1) always follow the
  version being built, so the setup program and the install script at a tag
  install that tag.
- DOC places (README, install guide, installer README) tell people what to
  download. They change only for a release, so a test build never sends
  anyone to it.

tests/unit/test_version_consistency.py checks both, using the patterns below.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# A release (1.4.0) or a pre-release (1.4.0a1, 1.4.0b1, 1.4.0rc1).
VERSION = r"\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?"
_V = rf"(?P<v>{VERSION})"

BUILD_PLACES: dict[str, list[str]] = {
    "pyproject.toml": [rf'(?m)^version = "{_V}"'],
    "scripts/install.ps1": [rf'\[string\]\$Version = "{_V}"'],
}

DOC_PLACES: dict[str, list[str]] = {
    "README.md": [
        rf"MDQC-Setup-{_V}\.exe",
        rf"releases/download/v{_V}/",
        rf"md-qc/v{_V}/scripts/install\.ps1",
        rf"refs/tags/v{_V}\.tar\.gz",
        rf"\*\*v{_V}\.\*\*",
    ],
    "docs/INSTALL.md": [
        rf"md-qc/v{_V}/scripts/install\.ps1",
        rf"refs/tags/v{_V}\.tar\.gz",
        rf"and see `mdqc {_V}`",
    ],
    "installer/README.md": [rf"MDQC-Setup-{_V}\.exe"],
}


def is_prerelease(version: str) -> bool:
    return re.search(r"[a-z]", version) is not None


def found_versions(places: dict[str, list[str]], root: Path = ROOT) -> dict[str, set[str]]:
    """Every version each file holds at the given patterns, by file."""
    out: dict[str, set[str]] = {}
    for rel, patterns in places.items():
        text = (root / rel).read_text(encoding="utf-8")
        seen: set[str] = set()
        for pattern in patterns:
            hits = [m.group("v") for m in re.finditer(pattern, text)]
            if not hits:
                raise SystemExit(f"{rel}: pattern not found: {pattern}")
            seen.update(hits)
        out[rel] = seen
    return out


def _rewrite(places: dict[str, list[str]], new: str) -> list[str]:
    changed = []
    for rel, patterns in places.items():
        path = ROOT / rel
        # Bytes in, bytes out: read_text/write_text would turn LF into CRLF
        # on Windows and rewrite every line of the file.
        text = path.read_bytes().decode("utf-8")
        before = text
        for pattern in patterns:
            text = re.sub(
                pattern,
                lambda m: m.group(0).replace(m.group("v"), new),
                text,
            )
        if text != before:
            path.write_bytes(text.encode("utf-8"))
            changed.append(rel)
    return changed


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not re.fullmatch(VERSION, argv[0]):
        print(__doc__)
        print("Give one version, such as 1.4.0 or 1.4.0rc1.", file=sys.stderr)
        return 2
    new = argv[0]
    changed = _rewrite(BUILD_PLACES, new)
    if is_prerelease(new):
        print(f"{new} is a test build: the README and install guides are left as they are.")
    else:
        changed += _rewrite(DOC_PLACES, new)
    for rel in changed:
        print(f"updated {rel}")
    print(f"Tag the merge commit v{new}. Add the release to CHANGELOG.md if you haven't.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
