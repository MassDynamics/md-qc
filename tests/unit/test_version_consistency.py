"""Every place that writes down the MDQC version agrees.

Uses the patterns in scripts/set_version.py. Build places always carry the
version in pyproject.toml. Doc places carry it too for a release; while
pyproject.toml holds a test build (1.4.0rc1), they still point at the last
release, which must be older.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]


def _set_version_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("set_version", ROOT / "scripts" / "set_version.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sv = _set_version_module()


def _pyproject_version() -> str:
    (only,) = sv.found_versions({"pyproject.toml": sv.BUILD_PLACES["pyproject.toml"]})[
        "pyproject.toml"
    ]
    return str(only)


def test_build_places_match_pyproject() -> None:
    version = _pyproject_version()
    for rel, seen in sv.found_versions(sv.BUILD_PLACES).items():
        assert seen == {version}, f"{rel} has {sorted(seen)}, pyproject.toml has {version}"


def test_doc_places_point_at_one_release() -> None:
    version = _pyproject_version()
    seen_all: set[str] = set()
    for rel, seen in sv.found_versions(sv.DOC_PLACES).items():
        seen_all |= seen
        assert len(seen) == 1, f"{rel} mentions several versions: {sorted(seen)}"
    assert len(seen_all) == 1, f"the docs disagree: {sorted(seen_all)}"
    (doc_version,) = seen_all
    if sv.is_prerelease(version):
        assert not sv.is_prerelease(doc_version), "the docs must never point at a test build"
        assert Version(doc_version) < Version(version)
    else:
        assert doc_version == version, f"docs say {doc_version}, pyproject.toml says {version}"


def test_set_version_rewrites_a_copy(tmp_path: Path) -> None:
    """The patterns rewrite what they find, and only that."""
    for rel in [*sv.BUILD_PLACES, *sv.DOC_PLACES]:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / rel).read_bytes())

    old_root = sv.ROOT
    try:
        sv.ROOT = tmp_path
        assert sv.main(["9.8.7rc1"]) == 0
        assert sv.found_versions(sv.BUILD_PLACES, tmp_path)["pyproject.toml"] == {"9.8.7rc1"}
        assert "9.8.7rc1" not in (tmp_path / "README.md").read_text(encoding="utf-8")

        assert sv.main(["9.8.7"]) == 0
        for seen in sv.found_versions(sv.DOC_PLACES, tmp_path).values():
            assert seen == {"9.8.7"}
    finally:
        sv.ROOT = old_root


def test_set_version_keeps_line_endings(tmp_path: Path) -> None:
    """A CRLF file stays CRLF and an LF file stays LF, on any platform."""
    for rel in [*sv.BUILD_PLACES, *sv.DOC_PLACES]:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
        if rel == "README.md":
            data = data.replace(b"\n", b"\r\n")
        target.write_bytes(data)

    old_root = sv.ROOT
    try:
        sv.ROOT = tmp_path
        assert sv.main(["9.8.7"]) == 0
    finally:
        sv.ROOT = old_root
    readme = (tmp_path / "README.md").read_bytes()
    assert b"\n" in readme and readme.count(b"\n") == readme.count(b"\r\n")
    assert b"\r\n" not in (tmp_path / "pyproject.toml").read_bytes()
