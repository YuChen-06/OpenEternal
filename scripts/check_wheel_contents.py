from __future__ import annotations

import argparse
import json
import tarfile
from pathlib import Path
from zipfile import ZipFile

SOP_IDS = frozenset(("claim-traceability", "db-safety", "wechat-daily-sync"))
SOP_PREFIX = "openeternal/_sops/"
WEB_NOTICES = "THIRD_PARTY_NOTICES.txt"
BUNDLED_LICENSES = "BUNDLED_LICENSES.json"
WEB_DIST = "web/dist"
# Sentinels for the app's main bundled runtime, not an exact dependency count.
_REQUIRED_BUNDLED_PACKAGES = {"react", "react-dom"}


def valid_bundled_licenses(raw: bytes) -> bool:
    try:
        entries = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(entries, list) or not entries:
        return False
    packages: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            return False
        for field in ("name", "version", "identifier", "text"):
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                return False
        packages.add(entry["name"])
    return _REQUIRED_BUNDLED_PACKAGES.issubset(packages)


def sdist_licenses_match(sdist: Path, bundled: bytes) -> bool:
    package_root = sdist.name.removesuffix(".tar.gz")
    with tarfile.open(sdist, "r:gz") as archive:
        path = f"{package_root}/{WEB_DIST}/{BUNDLED_LICENSES}"
        members = [member for member in archive.getmembers() if member.name == path]
        if len(members) != 1 or not members[0].isreg():
            return False
        entry = archive.extractfile(members[0])
        return entry is not None and entry.read() == bundled


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the OpenEternal release wheel surface.")
    parser.add_argument("wheel", type=Path)
    parser.add_argument(
        "--require-sdist", action="store_true", help="Verify the source archive beside the wheel."
    )
    args = parser.parse_args()
    wheel = args.wheel
    if wheel.is_dir():
        candidates = sorted(wheel.glob("openeternal-*.whl"))
        if len(candidates) != 1:
            raise SystemExit(f"expected one OpenEternal wheel in {wheel}, got {candidates}")
        wheel = candidates[0]

    with ZipFile(wheel) as archive:
        names = set(archive.namelist())
        entry_points_name = next(
            (name for name in names if name.endswith(".dist-info/entry_points.txt")),
            None,
        )
        entry_points = (
            archive.read(entry_points_name).decode("utf-8") if entry_points_name else ""
        )
        repo = Path(__file__).resolve().parents[1]
        notices_archive_path = f"{WEB_DIST}/{WEB_NOTICES}"
        notices_source_path = repo / "web" / "public" / WEB_NOTICES
        notices_match = (
            notices_archive_path in names
            and notices_source_path.is_file()
            and archive.read(notices_archive_path) == notices_source_path.read_bytes()
        )
        bundled_member = f"{WEB_DIST}/{BUNDLED_LICENSES}"
        bundled = archive.read(bundled_member) if bundled_member in names else b""
        built_report = repo / WEB_DIST / BUNDLED_LICENSES
        bundled_matches_build = (
            valid_bundled_licenses(bundled)
            and built_report.is_file()
            and bundled == built_report.read_bytes()
        )

    sop_files = {name for name in names if name.startswith(SOP_PREFIX) and not name.endswith("/")}
    checks = {
        "canonical_sops": sop_files == {f"{SOP_PREFIX}{sop}.md" for sop in SOP_IDS},
        "cli_entry_point": "openeternal = openeternal.__main__:main" in entry_points,
        "web_server": "web/server/main.py" in names,
        "web_static_index": "web/dist/index.html" in names,
        "web_third_party_notices": notices_match,
        "web_static_assets": any(name.startswith("web/dist/assets/") for name in names),
        "web_bundled_licenses": bundled_matches_build,
    }
    if args.require_sdist:
        candidates = sorted(wheel.parent.glob("openeternal-*.tar.gz"))
        checks["sdist_bundled_licenses"] = (
            len(candidates) == 1
            and bundled_matches_build
            and sdist_licenses_match(candidates[0], bundled)
        )
    print(json.dumps({"checks": checks, "entries": len(names)}, sort_keys=True))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
