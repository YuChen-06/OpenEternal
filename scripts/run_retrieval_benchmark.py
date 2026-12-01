#!/usr/bin/env python
"""Retrieval benchmark runner.

Seeds a temporary SQLite DB with benchmark fixture data, runs the
PersonCardService recall pipeline, and computes precision@K, recall@K,
and NDCG metrics.

Output: JSON report in .openeternal/reports/retrieval_benchmark/
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from retrieval.cases import RETRIEVAL_CASES, RetrievalCase

from openeternal.core.recall.person_card import PersonCardService
from openeternal.interfaces.errors import NotFoundError
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.models import (
    Base,
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    PersonAliasORM,
    PersonORM,
)

# ── Metrics ──────────────────────────────────────────────────────────


def precision_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        return 0.0
    top_k = retrieved[:k]
    hits = sum(1 for r in top_k if r in relevant)
    return hits / k


def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 1.0
    top_k = retrieved[:k]
    hits = sum(1 for r in top_k if r in relevant)
    return hits / len(relevant)


def ndcg(retrieved: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 1.0

    def dcg_at_k(items: list[str], k: int) -> float:
        return sum(
            (1.0 if item in relevant else 0.0) / math.log2(i + 2)
            for i, item in enumerate(items[:k])
        )

    actual_dcg = dcg_at_k(retrieved, k)
    ideal_items = sorted(retrieved, key=lambda x: (x not in relevant))
    ideal_dcg = dcg_at_k(ideal_items, k)
    if ideal_dcg == 0:
        return 0.0
    return actual_dcg / ideal_dcg


# ── DB Seeding ───────────────────────────────────────────────────────


def seed_db(db_path: Path, case: RetrievalCase) -> None:
    session = open_session(str(db_path))
    try:
        # Collect all person_keys from evidence, claims, and aliases
        person_keys: set[str] = set()
        for ev in case.seed_evidence:
            person_keys.add(ev.person_key)
        for cl in case.seed_claims:
            person_keys.add(cl.person_key)
        for alias_def in case.seed_aliases:
            person_keys.add(alias_def.canonical)

        # Seed person table first (must exist before person_alias FK references)
        for pk in sorted(person_keys):
            display_name = pk.split(":")[-1].replace(".", " ").title()
            session.add(PersonORM(id=pk, display_name=display_name, created_at="2026-01-01T00:00:00Z"))
        session.flush()
        # Collect all aliases: (person_id, alias) pairs, deduped
        alias_pairs: set[tuple[str, str]] = set()
        for pk in sorted(person_keys):
            alias_pairs.add((pk, pk))
        # Register query_person name as alias
        if case.query_person and person_keys:
            matching_pk = None
            for pk in person_keys:
                suffix = pk.split(":")[-1].lower()
                if suffix == case.query_person.lower():
                    matching_pk = pk
                    break
            if matching_pk is None:
                matching_pk = sorted(person_keys)[0]
            alias_pairs.add((matching_pk, case.query_person))
        # Explicit aliases from case
        for alias_def in case.seed_aliases:
            alias_pairs.add((alias_def.canonical, alias_def.canonical))
            for alias in alias_def.aliases:
                alias_pairs.add((alias_def.canonical, alias))
        for person_id, alias in sorted(alias_pairs):
            session.add(PersonAliasORM(person_id=person_id, alias=alias))

        # Seed evidence
        for ev in case.seed_evidence:
            session.add(
                EvidenceORM(
                    id=ev.evidence_id,
                    content=ev.content or f"evidence {ev.evidence_id}",
                    source=f"benchmark://{ev.evidence_id}",
                    captured_at=ev.captured_at,
                    type=ev.source_type,
                    metadata_json=json.dumps(
                        {"people": [ev.person_key]}, ensure_ascii=False
                    ),
                )
            )
        # Seed claims
        for cl in case.seed_claims:
            session.add(
                ClaimORM(
                    id=cl.claim_id,
                    claim_type=cl.claim_type,
                    entity_key=cl.entity_key or cl.person_key,
                    content=cl.content,
                    confidence=cl.confidence,
                    evidence_ids=json.dumps([cl.evidence_id], ensure_ascii=False),
                    state=(cl.state if cl.state else ("flagged" if cl.flagged else "active")),
                    created_at=cl.created_at,
                    metadata_json="{}",
                    memory_level=cl.memory_level,
                )
            )
        # Seed relations
        for rel in case.seed_relations:
            now = "2026-01-15T10:00:00Z"
            session.add(
                ClaimRelationORM(
                    id=rel.relation_id,
                    source_claim_id=rel.source_claim_id,
                    target_claim_id=rel.target_claim_id,
                    relation_type=rel.relation_type,
                    confidence=rel.confidence,
                    evidence_ids="[]",
                    inferred_by="benchmark",
                    created_at=now,
                    updated_at=now,
                )
            )
        session.commit()
    finally:
        session.close()
        session.invalidate()
        bind = session.get_bind()
        if bind is not None:
            bind.dispose()


# ── Benchmark Runner ─────────────────────────────────────────────────


def run_case(case: RetrievalCase, db_path: Path) -> dict:
    seed_db(db_path, case)
    session = open_session(str(db_path), readonly=True)
    try:
        try:
            svc = PersonCardService.from_session_for_person(session=session, name=case.query_person)
            card = svc.build_person_card(
                name=case.query_person,
                limit_claims=case.limit_claims,
            )
            retrieved_ids = [c["id"] for c in card.claims]
            answer_mode = card.answer_contract.mode
            answer_reasons = card.answer_contract.reason_codes
        except (ValueError, NotFoundError):
            # Person not found in alias map — expected for "person-not-found" case
            retrieved_ids = []
            answer_mode = "refused"
            answer_reasons = ["person_not_found"]
    finally:
        session.close()
        session.invalidate()
        bind = session.get_bind()
        if bind is not None:
            bind.dispose()

    relevant = set(case.expected_claim_ids)
    k = max(len(relevant), len(retrieved_ids), 1)

    return {
        "case_id": case.id,
        "description": case.description,
        "query_person": case.query_person,
        "expected_claim_ids": case.expected_claim_ids,
        "retrieved_claim_ids": retrieved_ids,
        "precision_at_k": round(precision_at_k(retrieved_ids, relevant, k), 4),
        "recall_at_k": round(recall_at_k(retrieved_ids, relevant, k), 4),
        "ndcg": round(ndcg(retrieved_ids, relevant, k), 4),
        "answer_contract_mode": answer_mode,
        "answer_contract_reasons": answer_reasons,
    }


def run_benchmark(cases: list[RetrievalCase] | None = None) -> dict:
    if cases is None:
        cases = RETRIEVAL_CASES

    results = []
    for case in cases:
        with tempfile.TemporaryDirectory(prefix="openeternal-benchmark-", ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "benchmark.db"
            # Create schema
            from sqlalchemy import create_engine

            engine = create_engine(f"sqlite:///{db_path}")
            Base.metadata.create_all(engine)
            engine.dispose()

            result = run_case(case, db_path)
            results.append(result)

    # Aggregate metrics
    n = len(results)
    avg_precision = round(sum(r["precision_at_k"] for r in results) / n, 4) if n else 0
    avg_recall = round(sum(r["recall_at_k"] for r in results) / n, 4) if n else 0
    avg_ndcg = round(sum(r["ndcg"] for r in results) / n, 4) if n else 0
    perfect_recall_count = sum(1 for r in results if r["recall_at_k"] == 1.0)

    return {
        "total_cases": n,
        "avg_precision_at_k": avg_precision,
        "avg_recall_at_k": avg_recall,
        "avg_ndcg": avg_ndcg,
        "perfect_recall_count": perfect_recall_count,
        "perfect_recall_rate": round(perfect_recall_count / n, 4) if n else 0,
        "cases": results,
    }


# ── CLI ──────────────────────────────────────────────────────────────


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run retrieval benchmark")
    parser.add_argument("--case", help="Run a single case by ID")
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / ".openeternal" / "reports" / "retrieval_benchmark"),
        help="Output directory for JSON report",
    )
    args = parser.parse_args()

    cases = RETRIEVAL_CASES
    if args.case:
        from retrieval.cases import get_case_by_id

        case = get_case_by_id(args.case)
        if not case:
            print(f"Unknown case: {args.case}", file=sys.stderr)
            return 1
        cases = [case]

    report = run_benchmark(cases)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Benchmark: {report['total_cases']} cases")
        print(f"  Avg precision@K: {report['avg_precision_at_k']}")
        print(f"  Avg recall@K:    {report['avg_recall_at_k']}")
        print(f"  Avg NDCG:        {report['avg_ndcg']}")
        print(f"  Perfect recall:  {report['perfect_recall_count']}/{report['total_cases']}")
        for c in report["cases"]:
            status = "PASS" if c["recall_at_k"] == 1.0 else "FAIL"
            print(f"  [{status}] {c['case_id']}: P={c['precision_at_k']} R={c['recall_at_k']} NDCG={c['ndcg']}")

    # Write report
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    from datetime import datetime, timezone

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = output_dir / f"benchmark_{ts}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if not args.json:
        print(f"  Report: {report_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
