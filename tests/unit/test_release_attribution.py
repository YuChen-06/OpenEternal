from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pytest

from scripts.check_wheel_contents import (
    BUNDLED_LICENSES,
    WEB_DIST,
    sdist_licenses_match,
    valid_bundled_licenses,
)


def _entry(name: str) -> dict[str, str]:
    return {"name": name, "version": "1.0.0", "identifier": "MIT", "text": "License fixture"}


def _report(*entries: dict[str, str]) -> bytes:
    return json.dumps(entries).encode()


def test_generated_bundle_report_shape() -> None:
    assert valid_bundled_licenses(_report(_entry("react"), _entry("react-dom")))


@pytest.mark.parametrize(
    "report",
    [
        b"",
        b"not-json",
        b"\xff",
        b"{}",
        b"[]",
        b"[true]",
        _report(_entry("react")),
        _report(_entry("react"), {**_entry("react-dom"), "text": " "}),
        _report(_entry("react"), {**_entry("react-dom"), "identifier": ""}),
    ],
)
def test_rejects_missing_or_invalid_bundle_report(report: bytes) -> None:
    assert not valid_bundled_licenses(report)


def test_source_archive_report_matches_built_wheel(tmp_path: Path) -> None:
    sdist = tmp_path / "openeternal-0.2.0.tar.gz"
    report = _report(_entry("react"), _entry("react-dom"))
    with tarfile.open(sdist, "w:gz") as archive:
        info = tarfile.TarInfo(f"openeternal-0.2.0/{WEB_DIST}/{BUNDLED_LICENSES}")
        info.size = len(report)
        archive.addfile(info, io.BytesIO(report))
    assert sdist_licenses_match(sdist, report)
    assert not sdist_licenses_match(sdist, b"altered")
