from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZipFile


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

    checks = {
        "cli_entry_point": "openeternal = openeternal.__main__:main" in entry_points,
        "web_server": "web/server/main.py" in names,
        "web_static_index": "web/dist/index.html" in names,
        "web_static_assets": any(name.startswith("web/dist/assets/") for name in names),
    }
    print(json.dumps({"checks": checks, "entries": len(names)}, sort_keys=True))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
