"""Retrieval regression harness.

Seeds an in-memory SQLite DB per retrieval benchmark case, invokes
PersonCardService recall, and verifies returned claim IDs against
expected sets.  Computes precision@K and set-Jaccard@k as pass/fail
metrics for CI regression gating.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openeternal.core.recall.person_card import PersonCardService
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.graph_store import GraphStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM
from openeternal.interfaces.errors import NotFoundError
from openeternal.utils.time import utc_now_iso
from tests.fixtures.retrieval.cases import RETRIEVAL_CASES, RetrievalCase

# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def precision_at_k(predicted: list[str], expected: set[str], k: int) -> float:
    """Precision@K: fraction of top-K predicted items that are expected."""
    if k == 0:
        return 1.0 if not expected else 0.0
    top_k = predicted[:k]
    hits = sum(1 for cid in top_k if cid in expected)
    return hits / k


def jaccard_at_k(predicted: list[str], expected: set[str], k: int) -> float:
    """Set-Jaccard@k: Jaccard similarity between top-K predicted and expected."""
    pred_set = set(predicted[:k])
    if not pred_set and not expected:
        return 1.0
    intersection = pred_set & expected
    union = pred_set | expected
    return len(intersection) / len(union) if union else 0.0


# ---------------------------------------------------------------------------
# DB seeding
# ---------------------------------------------------------------------------


def _seed_case(db_path: Path, case: RetrievalCase) -> None:
    """Seed a fresh SQLite DB with evidence, claims, aliases, and relations."""
    session = open_session(str(db_path))
    try:
        # --- Aliases ---
        alias_map: dict[str, list[str]] = {}
        for sa in case.seed_aliases:
            alias_map[sa.canonical] = list(sa.aliases)
        # Auto-generate alias from query_person when no explicit aliases exist
        seeded_person_keys = {sc.person_key for sc in case.seed_claims}
        seeded_person_keys.update(sa.canonical for sa in case.seed_aliases)
        for pk in seeded_person_keys:
            if pk not in alias_map:
                name = pk.split(":", 1)[-1] if ":" in pk else pk
                alias_map[pk] = [name.capitalize()]
        # Ensure query_person resolves: add it as alias if missing
        query_lower = case.query_person.lower()
        resolved = False
        for _pk, aliases in alias_map.items():
            if case.query_person in aliases or query_lower in [a.lower() for a in aliases]:
                resolved = True
                break
        if not resolved and case.seed_claims:
            pk = case.seed_claims[0].person_key
            alias_map.setdefault(pk, []).append(case.query_person)
        if alias_map:
            alias_path = db_path.parent / f"aliases-{case.id}.json"
            alias_path.write_text(
                json.dumps(alias_map, ensure_ascii=False), encoding="utf-8"
            )
            IdentityStore(session).import_aliases(path=alias_path)

        # --- Evidence ---
        for se in case.seed_evidence:
            session.add(
                EvidenceORM(
                    id=se.evidence_id,
                    content=se.content or f"evidence for {se.person_key}",
                    source=f"test://{se.evidence_id}",
                    captured_at=se.captured_at,
                    ingested_at=se.captured_at,
                    type=se.source_type,
                    metadata_json=json.dumps(
                        {"people": [se.person_key]}, ensure_ascii=False
                    ),
                    is_deleted=0,
                )
            )

        # --- Claims ---
        for sc in case.seed_claims:
            state = "active"
            if sc.state:
                state = sc.state
            elif sc.flagged:
                state = "flagged"
            session.add(
                ClaimORM(
                    id=sc.claim_id,
                    claim_type=sc.claim_type,
                    entity_key=sc.entity_key or sc.person_key,
                    content=sc.content,
                    confidence=sc.confidence,
                    evidence_ids=json.dumps([sc.evidence_id]),
                    state=state,
                    created_at=sc.created_at,
                    metadata_json="{}",
                    memory_level=sc.memory_level,
                )
            )

        # --- Relations ---
        if case.seed_relations:
            graph_store = GraphStore(session)
            now = utc_now_iso()
            for sr in case.seed_relations:
                graph_store.add_relation(
                    relation_id=sr.relation_id,
                    source_claim_id=sr.source_claim_id,
                    target_claim_id=sr.target_claim_id,
                    relation_type=sr.relation_type,
                    confidence=sr.confidence,
                    evidence_ids=[],
                    inferred_by="test",
                    created_at=now,
                    updated_at=now,
                )

        session.commit()
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case",
    RETRIEVAL_CASES,
    ids=[c.id for c in RETRIEVAL_CASES],
)
def test_retrieval_recall(case: RetrievalCase, tmp_path: Path) -> None:
    db_path = tmp_path / f"recall-{case.id}.db"
    _seed_case(db_path, case)

    session = open_session(str(db_path))
    try:
        svc = PersonCardService.from_session_for_person(
            session=session,
            name=case.query_person,
        )
        try:
            card = svc.build_person_card(
                name=case.query_person,
                limit_claims=case.limit_claims,
            )
            returned_ids = [c.get("id") for c in card.claims]
        except (ValueError, NotFoundError):
            # Person not found in alias map → empty result
            returned_ids = []
    finally:
        session.close()
    expected_set = set(case.expected_claim_ids)
    k = len(case.expected_claim_ids)

    # Precision@K: every returned claim should be expected
    p_at_k = precision_at_k(returned_ids, expected_set, k)
    assert p_at_k == 1.0, (
        f"[{case.id}] precision@{k} = {p_at_k:.2f}, "
        f"expected all of {case.expected_claim_ids}, got {returned_ids[:k]}"
    )

    # Set-Jaccard@k: returned top-K must match expected set exactly
    jac = jaccard_at_k(returned_ids, expected_set, k)
    assert jac == 1.0, (
        f"[{case.id}] jaccard@{k} = {jac:.2f}, "
        f"expected {expected_set}, got {set(returned_ids[:k])}"
    )
