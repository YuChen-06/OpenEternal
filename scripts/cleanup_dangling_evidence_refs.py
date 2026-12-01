"""Clean up dangling evidence references.

Claims that reference non-existent evidence records produce integrity warnings.
This script nullifies the evidence_ids field on such claims so the broken links
are removed while the claim content itself is preserved.

Usage:
    uv run python scripts/cleanup_dangling_evidence_refs.py [--dry-run]
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys

from openeternal.infrastructure.paths import get_data_dir


def _resolve_db_path() -> str:
    """Resolve database path respecting OPENETERNAL_DB_PATH override."""
    env_path = os.getenv("OPENETERNAL_DB_PATH")
    if env_path:
        return env_path
    return str(get_data_dir() / "db" / "openeternal.db")


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    db_path = _resolve_db_path()

    if not os.path.isfile(db_path):
        print(f"Database not found: {db_path}")
        sys.exit(1)

    print(f"Database: {db_path}")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # Check tables exist
    tables = set()
    for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall():
        tables.add(row[0])

    if "claim" not in tables or "evidence" not in tables:
        print("Required tables 'claim' or 'evidence' not found.")
        conn.close()
        return

    # Find claims whose evidence_ids reference non-existent evidence
    rows = conn.execute("""
        SELECT c.id, c.entity_key, c.evidence_ids,
               substr(c.content, 1, 120) AS content_preview
        FROM claim c
        WHERE c.evidence_ids IS NOT NULL
          AND c.evidence_ids != '[]'
          AND c.evidence_ids != ''
    """).fetchall()

    print(f"Total claims with evidence_ids set: {len(rows)}")

    # Find which ones have dangling references
    claim_ids_to_fix = []
    for r in rows:
        try:
            eids = json.loads(r["evidence_ids"])
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(eids, list) or not eids:
            continue

        # Check each evidence ID
        has_missing = False
        for eid in eids:
            ev = conn.execute(
                "SELECT 1 FROM evidence WHERE id = ?", (str(eid),)
            ).fetchone()
            if ev is None:
                has_missing = True
                break

        if has_missing:
            claim_ids_to_fix.append(r)

    print(f"Dangling claims to fix: {len(claim_ids_to_fix)}")
    print()

    # Show sample
    for r in claim_ids_to_fix[:10]:
        print(f"  [{r['entity_key']}] {r['id']}")
        print(f"    {r['content_preview']}")
        print()

    if len(claim_ids_to_fix) > 10:
        print(f"  ... and {len(claim_ids_to_fix) - 10} more")
        print()

    if dry_run:
        print(f"[dry-run] Would update {len(claim_ids_to_fix)} claims.")
        print("Run without --dry-run to apply.")
        conn.close()
        return

    # Apply fix: set evidence_ids to empty array
    ids = [r["id"] for r in claim_ids_to_fix]
    updated = 0
    for cid in ids:
        conn.execute(
            "UPDATE claim SET evidence_ids = '[]' WHERE id = ?", (cid,)
        )
        updated += 1

    conn.commit()
    conn.close()
    print(f"Updated {updated} claims — evidence_ids set to empty array. ✓")


if __name__ == "__main__":
    main()
