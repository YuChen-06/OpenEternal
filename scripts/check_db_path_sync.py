from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))

    from openeternal.infrastructure.db.diagnostics import canonical_db_path
    from openeternal.infrastructure.paths import get_db_dir, get_sqlite_db_path

    canonical = canonical_db_path()
    resolved = get_sqlite_db_path(None)
    db_dir = get_db_dir()

    errors: list[str] = []
    if db_dir.name != "db":
        errors.append(f"database directory should end with 'db', got: {db_dir}")
    if resolved != canonical:
        errors.append(f"default resolved DB path mismatch: {resolved} != {canonical}")
    if os.getenv("OPENETERNAL_VERIFICATION_MODE") == "shadow":
        if resolved != canonical or db_dir != canonical.parent:
            errors.append(f"shadow DB path escapes isolated data root: {resolved}")
    elif not str(canonical).replace("\\", "/").endswith(".openeternal/db/openeternal.db"):
        errors.append(f"canonical DB path drifted: {canonical}")

    if errors:
        for err in errors:
            print(err)
        return 1

    print(f"db path checks passed: {canonical}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
