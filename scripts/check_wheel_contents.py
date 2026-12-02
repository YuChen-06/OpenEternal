from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

SOP_IDS = frozenset(("claim-traceability", "db-safety", "wechat-daily-sync"))
SOP_PREFIX = "openeternal/_sops/"
WEB_NOTICES = "THIRD_PARTY_NOTICES.txt"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the OpenEternal release wheel surface.")
    parser.add_argument("wheel", type=Path)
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
        notices_archive_path = f"web/dist/{WEB_NOTICES}"
        notices_source_path = Path(__file__).resolve().parents[1] / "web" / "public" / WEB_NOTICES
        notices_match = (
            notices_archive_path in names
            and notices_source_path.is_file()
            and archive.read(notices_archive_path) == notices_source_path.read_bytes()
        )

    sop_files = {name for name in names if name.startswith(SOP_PREFIX) and not name.endswith("/")}
    checks = {
        "canonical_sops": sop_files == {f"{SOP_PREFIX}{sop}.md" for sop in SOP_IDS},
        "cli_entry_point": "openeternal = openeternal.__main__:main" in entry_points,
        "web_server": "web/server/main.py" in names,
        "web_static_index": "web/dist/index.html" in names,
        "web_third_party_notices": notices_match,
        "web_static_assets": any(name.startswith("web/dist/assets/") for name in names),
    }
    print(json.dumps({"checks": checks, "entries": len(names)}, sort_keys=True))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
