#!/usr/bin/env python
"""Batch cleanup of flagged claims.

Phase A: Delete world noise + reactivate high-confidence flagged claims.

Usage:
    python scripts/cleanup_flagged_claims.py --dry-run
    python scripts/cleanup_flagged_claims.py --execute
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / ".openeternal" / "db" / "openeternal.db"

WORLD_NOISE_PATTERNS = [
    "%hello world%",
    "%the world%",
    "%world%",
    "%timezone%",
]


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def count_world_noise(conn: sqlite3.Connection) -> int:
    """Count claims matching world noise patterns."""
    conditions = " OR ".join(["content LIKE ?" for _ in WORLD_NOISE_PATTERNS])
    query = f"SELECT COUNT(*) FROM claim WHERE state = 'flagged' AND ({conditions})"
    return conn.execute(query, WORLD_NOISE_PATTERNS).fetchone()[0]


def get_world_noise_ids(conn: sqlite3.Connection) -> list[str]:
    """Get IDs of world noise claims."""
    conditions = " OR ".join(["content LIKE ?" for _ in WORLD_NOISE_PATTERNS])
    query = f"SELECT id FROM claim WHERE state = 'flagged' AND ({conditions})"
    return [row[0] for row in conn.execute(query, WORLD_NOISE_PATTERNS).fetchall()]


def get_reactivatable_claims(conn: sqlite3.Connection) -> list[dict]:
    """Get high-confidence flagged claims that passed safety gate."""
    query = """
    SELECT id, claim_type, confidence, content, entity_key, memory_level
    FROM claim
    WHERE state = 'flagged'
    AND confidence >= 0.6
    AND json_extract(metadata_json, '$.safety_gate.decision') = 'PASS'
    AND content NOT LIKE '%hello world%'
    AND content NOT LIKE '%the world%'
    AND content NOT LIKE '%world%'
    AND content NOT LIKE '%timezone%'
    """
    rows = conn.execute(query).fetchall()
    return [dict(r) for r in rows]


def execute_cleanup(
    *,
    dry_run: bool = True,
    delete_noise: bool = True,
    reactivate_high_conf: bool = True,
) -> dict:
    """Execute the cleanup operations."""
    conn = get_conn()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    report = {
        "timestamp": ts,
        "dry_run": dry_run,
        "operations": [],
        "totals": {
            "noise_deleted": 0,
            "claims_reactivated": 0,
        },
    }

    # Phase 1: Delete world noise
    if delete_noise:
        noise_ids = get_world_noise_ids(conn)
        report["operations"].append({
            "operation": "delete_world_noise",
            "count": len(noise_ids),
            "sample_ids": noise_ids[:5],
        })

        if not dry_run and noise_ids:
            placeholders = ",".join(["?" for _ in noise_ids])
            conn.execute(
                f"UPDATE claim SET state = 'incorrect' WHERE id IN ({placeholders})",
                noise_ids,
            )
            report["totals"]["noise_deleted"] = len(noise_ids)
            print(f"[noise] Marked {len(noise_ids)} world noise claims as 'incorrect'")

    # Phase 2: Reactivate high-confidence flagged claims
    if reactivate_high_conf:
        reactivatable = get_reactivatable_claims(conn)
        report["operations"].append({
            "operation": "reactivate_high_confidence",
            "count": len(reactivatable),
            "sample": [
                {
                    "id": c["id"],
                    "confidence": c["confidence"],
                    "content": c["content"][:60],
                    "entity_key": c["entity_key"],
                }
                for c in reactivatable[:5]
            ],
        })

        if not dry_run and reactivatable:
            ids = [c["id"] for c in reactivatable]
            placeholders = ",".join(["?" for _ in ids])
            conn.execute(
                f"UPDATE claim SET state = 'active' WHERE id IN ({placeholders})",
                ids,
            )
            report["totals"]["claims_reactivated"] = len(reactivatable)
            print(f"[reactivate] Marked {len(reactivatable)} high-confidence claims as 'active'")

    if not dry_run:
        conn.commit()

    # Final stats
    active = conn.execute("SELECT COUNT(*) FROM claim WHERE state = 'active'").fetchone()[0]
    flagged = conn.execute("SELECT COUNT(*) FROM claim WHERE state = 'flagged'").fetchone()[0]
    incorrect = conn.execute("SELECT COUNT(*) FROM claim WHERE state = 'incorrect'").fetchone()[0]
    report["final_stats"] = {
        "active": active,
        "flagged": flagged,
        "incorrect": incorrect,
    }

    conn.close()
    return report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Batch cleanup of flagged claims")
    parser.add_argument("--dry-run", action="store_true", default=False, help="Show what would be done")
    parser.add_argument("--execute", action="store_true", default=False, help="Execute the cleanup")
    parser.add_argument("--noise-only", action="store_true", help="Only delete noise claims")
    parser.add_argument("--reactivate-only", action="store_true", help="Only reactivate high-conf claims")
    args = parser.parse_args()

    if not args.dry_run and not args.execute:
        print("Error: must specify --dry-run or --execute")
        return 1

    delete_noise = not args.reactivate_only
    reactivate_high_conf = not args.noise_only

    report = execute_cleanup(
        dry_run=args.dry_run,
        delete_noise=delete_noise,
        reactivate_high_conf=reactivate_high_conf,
    )

    # Write report
    report_dir = ROOT / ".openeternal" / "reports" / "cleanup"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"cleanup_{report['timestamp']}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\nReport: {report_path}")
    print(json.dumps(report["totals"], indent=2))
    if "final_stats" in report:
        print(f"Final stats: {json.dumps(report['final_stats'], indent=2)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
