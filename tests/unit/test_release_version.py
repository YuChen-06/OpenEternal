from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_release_version import check_version

VERSION = "1.2.3"
METADATA = {
    "pyproject.toml": '[project]\nversion = "1.2.3"\n',
    "uv.lock": '[[package]]\nversion = "1.2.3"\nsource = { editable = "." }\n',
    "src/openeternal/__init__.py": '__version__ = "1.2.3"\n',
    "web/package.json": '{"version": "1.2.3"}',
    "web/package-lock.json": '{"version": "1.2.3", "packages": {"": {"version": "1.2.3"}}}',
}


@pytest.fixture
def candidate(tmp_path: Path) -> Path:
    for name, contents in METADATA.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("tag", [None, "v1.2.3"])
def test_accepts_branch_and_matching_tag(candidate: Path, tag: str | None) -> None:
    check_version(candidate, VERSION, tag)


@pytest.mark.parametrize("tag", ["", "1.2.3", "v1.2.4"])
def test_rejects_wrong_tag(candidate: Path, tag: str) -> None:
    with pytest.raises(SystemExit, match=r"must be v1\.2\.3"):
        check_version(candidate, VERSION, tag)


@pytest.mark.parametrize("version", ["v1.2.3", "01.2.3", "1.2.3-alpha.1"])
def test_rejects_noncanonical_version(candidate: Path, version: str) -> None:
    with pytest.raises(SystemExit, match="MAJOR.MINOR.PATCH"):
        check_version(candidate, version, None)


@pytest.mark.parametrize("path", METADATA)
def test_rejects_version_drift(candidate: Path, path: str) -> None:
    (candidate / path).write_text(METADATA[path].replace(VERSION, "1.2.4", 1), encoding="utf-8")
    with pytest.raises(SystemExit, match=r"expected candidate version 1\.2\.3"):
        check_version(candidate, VERSION, None)


def test_checks_root_lock_entry_separately(candidate: Path) -> None:
    lock = candidate / "web/package-lock.json"
    lock.write_text(
        "1.2.4".join(METADATA["web/package-lock.json"].rsplit(VERSION, 1)), encoding="utf-8"
    )
    with pytest.raises(SystemExit, match=r"package-lock\.json \(root package\)"):
        check_version(candidate, VERSION, None)
