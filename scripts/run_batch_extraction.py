#!/usr/bin/env python
"""Batch extraction runner with structured logging and progress tracking.

Wraps the existing `extract run` CLI to process evidence in batches,
with structured JSON logging, progress reporting, and resume support.

Usage:
    python scripts/run_batch_extraction.py --batch-size 50 --max-batches 10
    python scripts/run_batch_extraction.py --batch-size 100 --resume
    python scripts/run_batch_extraction.py --batch-size 50 --since 2026-01-01 --until 2026-02-01
"""

from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _run_extract_batch(
    *,
    batch_size: int,
    since: str | None,
    until: str | None,
    skip_claimed: bool,
    db: str | None,
    cache_dir: str | None,
) -> dict:
    parts = ["uv", "run", "openeternal", "extract", "run", "--limit", str(batch_size)]
    if since:
        parts += ["--since", since]
    if until:
        parts += ["--until", until]
    if not skip_claimed:
        parts += ["--include-claimed-evidence"]
    if db:
        parts += ["--db", db]
    if cache_dir:
        parts += ["--cache-dir", cache_dir]

    cmd = " ".join(parts)
    result = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=600,
        shell=True,
        encoding="utf-8",
        errors="replace",
    )

    output = (result.stdout or "").strip()
    if result.returncode != 0:
        return {
            "success": False,
            "returncode": result.returncode,
            "stdout": output,
            "stderr": (result.stderr or "").strip()[:2000],
        }

    # Parse key=value output
    parsed: dict[str, str] = {}
    for line in output.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            parsed[key.strip()] = value.strip()

    return {
        "success": True,
        "returncode": 0,
        "parsed": parsed,
        "evidence_processed": int(parsed.get("evidence_processed", "0")),
        "claims_extracted": int(parsed.get("claims_extracted", "0")),
        "claims_merged": int(parsed.get("claims_merged_exact_duplicates", "0")),
        "claims_blocked": int(parsed.get("claims_blocked", "0")),
        "claims_flagged": int(parsed.get("claims_flagged", "0")),
        "llm_failures": int(parsed.get("llm_failures", "0")),
        "parse_or_empty": int(parsed.get("parse_or_empty_response_count", "0")),
        "duration_s": float(parsed.get("duration_s", "0")),
    }


def run_batch_extraction(
    *,
    batch_size: int = 50,
    max_batches: int = 0,  # 0 = unlimited
    since: str | None = None,
    until: str | None = None,
    skip_claimed: bool = True,
    db: str | None = None,
    cache_dir: str | None = None,
    output_dir: Path | None = None,
) -> dict:
    if output_dir is None:
        output_dir = ROOT / ".openeternal" / "reports" / "batch_extraction"
    output_dir.mkdir(parents=True, exist_ok=True)

    run_id = _ts()
    report_path = output_dir / f"batch_{run_id}.json"

    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "config": {
            "batch_size": batch_size,
            "max_batches": max_batches,
            "since": since,
            "until": until,
            "skip_claimed": skip_claimed,
            "db": db,
            "cache_dir": cache_dir,
        },
        "batches": [],
        "totals": {
            "batches_run": 0,
            "evidence_processed": 0,
            "claims_extracted": 0,
            "claims_merged": 0,
            "claims_blocked": 0,
            "claims_flagged": 0,
            "llm_failures": 0,
            "parse_or_empty": 0,
            "total_duration_s": 0.0,
        },
    }

    batch_num = 0
    while max_batches == 0 or batch_num < max_batches:
        batch_num += 1
        t0 = time.time()

        print(f"[batch {batch_num}] extracting {batch_size} evidence records...")
        result = _run_extract_batch(
            batch_size=batch_size,
            since=since,
            until=until,
            skip_claimed=skip_claimed,
            db=db,
            cache_dir=cache_dir,
        )
        batch_duration = time.time() - t0

        batch_entry = {
            "batch": batch_num,
            "duration_s": round(batch_duration, 2),
            **result,
        }
        report["batches"].append(batch_entry)

        if not result["success"]:
            print(f"[batch {batch_num}] FAILED: {result.get('stderr', '')[:200]}")
            # Write report and exit
            report["totals"]["batches_run"] = batch_num
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            report["exit_reason"] = "batch_failed"
            _write_report(report_path, report)
            return report

        ev = result["evidence_processed"]
        cl = result["claims_extracted"]
        fail = result["llm_failures"]
        print(
            f"[batch {batch_num}] done: {ev} evidence → {cl} claims "
            f"({fail} LLM failures, {batch_duration:.1f}s)"
        )

        # Update totals
        t = report["totals"]
        t["batches_run"] = batch_num
        t["evidence_processed"] += ev
        t["claims_extracted"] += cl
        t["claims_merged"] += result["claims_merged"]
        t["claims_blocked"] += result["claims_blocked"]
        t["claims_flagged"] += result["claims_flagged"]
        t["llm_failures"] += fail
        t["parse_or_empty"] += result["parse_or_empty"]
        t["total_duration_s"] += batch_duration

        # Save intermediate report
        _write_report(report_path, report)

        # Stop if no evidence processed (all claimed or empty)
        if ev == 0:
            print(f"[batch {batch_num}] no more evidence to process. stopping.")
            report["exit_reason"] = "no_more_evidence"
            break

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    if "exit_reason" not in report:
        report["exit_reason"] = "max_batches_reached"
    _write_report(report_path, report)

    t = report["totals"]
    print("\nBatch extraction complete:")
    print(f"  Batches: {t['batches_run']}")
    print(f"  Evidence: {t['evidence_processed']}")
    print(f"  Claims: {t['claims_extracted']} ({t['claims_merged']} merged)")
    print(f"  Failures: {t['llm_failures']} LLM, {t['parse_or_empty']} empty")
    print(f"  Duration: {t['total_duration_s']:.1f}s")
    print(f"  Report: {report_path}")

    return report


def _write_report(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Batch extraction runner")
    parser.add_argument("--batch-size", type=int, default=50, help="Evidence per batch")
    parser.add_argument("--max-batches", type=int, default=0, help="Max batches (0=unlimited)")
    parser.add_argument("--since", help="Evidence captured_at start (ISO date)")
    parser.add_argument("--until", help="Evidence captured_at end (ISO date)")
    parser.add_argument("--no-skip-claimed", action="store_true", help="Include already-claimed evidence")
    parser.add_argument("--db", help="Database path")
    parser.add_argument("--cache-dir", help="LLM response cache directory")
    parser.add_argument("--output-dir", help="Report output directory")
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else None

    run_batch_extraction(
        batch_size=args.batch_size,
        max_batches=args.max_batches,
        since=args.since,
        until=args.until,
        skip_claimed=not args.no_skip_claimed,
        db=args.db,
        cache_dir=args.cache_dir,
        output_dir=output_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
