from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import (
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    SessionMemoryORM,
)

runner = CliRunner()


def _import_aliases(session, tmp_path: Path, mapping: dict[str, list[str]]) -> None:
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    IdentityStore(session).import_aliases(path=alias_path)


def _representative_path(
    *,
    node_path: list[str],
    relation_ids: list[str],
    relation_types: list[str],
    path_confidence: float,
    traversal_directions: list[str] | None = None,
) -> dict[str, object]:
    traversal_directions = traversal_directions or ["forward"] * len(relation_ids)
    steps = []
    for hop, (from_claim_id, to_claim_id, relation_id, relation_type, direction) in enumerate(
        zip(
            node_path[:-1],
            node_path[1:],
            relation_ids,
            relation_types,
            traversal_directions,
            strict=True,
        ),
        start=1,
    ):
        steps.append(
            {
                "hop": hop,
                "from_claim_id": from_claim_id,
                "to_claim_id": to_claim_id,
                "relation_id": relation_id,
                "relation_type": relation_type,
                "traversal_direction": direction,
            }
        )
    return {
        "source_claim_id": node_path[0],
        "target_claim_id": node_path[-1],
        "hop_count": len(relation_ids),
        "path_confidence": path_confidence,
        "node_path": node_path,
        "relation_path": relation_types,
        "relation_ids": relation_ids,
        "steps": steps,
        "summary": (
            f"path 1: {node_path[0]} reaches {node_path[-1]} "
            f"in {len(relation_ids)} hops via {' -> '.join(node_path)} "
            f"({', '.join(relation_types)})"
        ),
    }


def test_recall_person_json_includes_grounded_answer_contract(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-grounded.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom likes tea",
                source="test://ev-001",
                captured_at="2026-04-18T00:00:00Z",
                ingested_at="2026-04-18T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add(
            ClaimORM(
                id="claim-001",
                claim_type="person_attribute",
                entity_key="person:mother",
                content="Mom likes tea",
                confidence=0.95,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-18T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["recall", "person", "--name", "mom", "--db", str(db_path), "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"] == {
        "mode": "grounded",
        "reason_codes": [],
        "grounded_claim_ids": ["claim-001"],
        "grounded_evidence_ids": ["ev-001"],
        "speculative_claim_ids": [],
        "speculative_notes": [],
        "conflict_detected": False,
        "conflict_receipt": None,
    }


def test_recall_person_json_show_memory_audit_is_opt_in_and_visible_only(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-memory-audit.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom likes tea",
                source="test://ev-001",
                captured_at="2026-04-18T00:00:00Z",
                ingested_at="2026-04-18T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add(
            ClaimORM(
                id="claim-001",
                claim_type="person_attribute",
                entity_key="person:mother",
                content="Mom likes tea",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-03-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
                access_count=5,
                last_accessed_at="2026-03-01T00:00:00Z",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--show-memory-audit",
            "--no-track-access",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["memory_audit"] == {
        "scope": "visible_claims_only",
        "visible_claim_count": 1,
        "level_counts": {"session": 0, "working": 1, "long_term": 0},
        "promote_eligible_count": 1,
        "demote_eligible_count": 1,
        "mixed_eligibility_count": 1,
        "auto_promoted_claim_count": 0,
    }
    assert payload["claims"][0]["memory_audit"]["eligible_actions"] == [
        "promote",
        "demote",
    ]
    promote_audit = payload["claims"][0]["memory_audit"]["actions"]["promote"]
    assert promote_audit["eligible"] is True
    assert promote_audit["suggested_next_level"] == "long_term"
    assert promote_audit["decision_basis"]["matched_on"] == "access_count"
    assert promote_audit["decision_basis"]["access_count"] == 5
    assert promote_audit["decision_basis"]["promote_after_accesses"] == 3
    assert promote_audit["decision_basis"]["promote_after_days"] == 3
    assert promote_audit["decision_basis"]["confidence"] == 0.9
    assert promote_audit["decision_basis"]["min_confidence_for_promote"] == 0.55
    assert promote_audit["decision_basis"]["days_since_created"] >= 7

    demote_audit = payload["claims"][0]["memory_audit"]["actions"]["demote"]
    assert demote_audit["eligible"] is True
    assert demote_audit["suggested_next_level"] == "session"
    assert demote_audit["decision_basis"]["matched_on"] == "stale_days"
    assert demote_audit["decision_basis"]["demote_after_days_no_access"] == 30
    assert demote_audit["decision_basis"]["last_seen_at"] == "2026-03-01T00:00:00Z"
    assert demote_audit["decision_basis"]["days_since_accessed"] >= 30


def test_recall_person_rejects_show_memory_audit_with_graph(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-memory-audit-graph.db"

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--graph",
            "--show-memory-audit",
        ],
    )

    assert result.exit_code != 0
    assert db_path.exists() is False


def test_recall_person_json_excludes_other_person_claims_that_only_share_evidence(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-shared-evidence-other-person.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {"person:mother": ["mom"], "person:friend": ["friend"]},
        )
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom and friend discussed tea and music",
                source="test://ev-001",
                captured_at="2026-04-18T00:00:00Z",
                ingested_at="2026-04-18T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother","person:friend"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-target",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-other",
                    claim_type="person_attribute",
                    entity_key="person:friend",
                    content="Friend is learning guitar",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["recall", "person", "--name", "mom", "--db", str(db_path), "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert [claim["id"] for claim in payload["claims"]] == ["claim-target"]
    assert payload["answer_contract"]["grounded_claim_ids"] == ["claim-target"]

    graph_result = runner.invoke(
        app,
        ["recall", "person", "--name", "mom", "--db", str(db_path), "--graph", "--format", "json"],
    )
    assert graph_result.exit_code == 0
    graph_payload = json.loads(graph_result.stdout)
    assert graph_payload["answer_contract"]["grounded_claim_ids"] == ["claim-target"]


def test_recall_person_json_avoids_iter_all_full_scan(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-no-full-scan.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom likes tea",
                source="test://ev-001",
                captured_at="2026-04-18T00:00:00Z",
                ingested_at="2026-04-18T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add(
            ClaimORM(
                id="claim-001",
                claim_type="person_attribute",
                entity_key="person:mother",
                content="Mom likes tea",
                confidence=0.95,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-18T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    with (
        patch.object(
            EvidenceStore,
            "iter_all",
            side_effect=AssertionError("iter_all should not be used in recall person"),
        ),
        patch.object(
            ClaimStore,
            "iter_all",
            side_effect=AssertionError("iter_all should not be used in recall person"),
        ),
    ):
        result = runner.invoke(app, ["recall", "person", "--name", "mom", "--db", str(db_path), "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"]["mode"] == "grounded"
    assert payload["claims"][0]["id"] == "claim-001"


def test_recall_person_graph_marks_relations_as_speculative(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-graph.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:john": ["John"],
                "person:jane": ["Jane"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John note",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John works with Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane coordinates the project",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["recall", "person", "--name", "John", "--graph", "--db", str(db_path), "--format", "json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"] == {
        "mode": "grounded",
        "reason_codes": [],
        "grounded_claim_ids": ["claim-001"],
        "grounded_evidence_ids": ["ev-001"],
        "speculative_claim_ids": [],
        "speculative_notes": [],
        "conflict_detected": False,
        "conflict_receipt": None,
    }
    assert payload["graph_overview"] == {
        "related_person_count": 1,
        "direct_relation_count": 1,
        "fallback_relation_count": 0,
        "top_related_person_keys": ["person:jane"],
    }
    assert payload["conflict_spotlight"] == {
        "conflict_person_count": 0,
        "top_conflicting_person_keys": [],
        "top_conflicts": [],
    }
    assert payload["related_persons"][0] == {
        "person_key": "person:jane",
        "name": "Jane",
        "relation": "RELATED_TO",
        "confidence": 0.7,
        "claim_count": 1,
        "evidence_count": 1,
        "related_claim_ids": ["claim-002"],
        "relation_ids": ["rel-001"],
        "evidence_ids": ["ev-001", "ev-002"],
        "inferred_by": ["system"],
        "graph_distance": 1,
        "is_direct": True,
        "used_evidence_people_fallback": False,
        "provenance_evidence_count": 2,
        "relation_count": 1,
        "summary": (
            "nearest RELATED_TO relation at distance 1; direct: true; "
            "evidence_people_fallback: false; 1 stored relation(s); "
            "2 provenance evidence item(s); inferred_by: system"
        ),
        "support_mode": "speculative",
        "support_note": (
            "Graph relation output is inferred context and should not be treated "
            "as a grounded fact."
        ),
        "representative_path": _representative_path(
            node_path=["claim-001", "claim-002"],
            relation_ids=["rel-001"],
            relation_types=["RELATED_TO"],
            path_confidence=0.7,
        ),
    }


def test_recall_person_graph_markdown_surfaces_relation_claims_and_provenance_counts(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-markdown.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:john": ["John"],
                "person:jane": ["Jane"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John note",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John works with Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane coordinates the project",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "John",
            "--graph",
            "--db",
            str(db_path),
            "--format",
            "markdown",
        ],
    )

    assert result.exit_code == 0
    assert "claims: 1" in result.stdout
    assert "stored relations: 1" in result.stdout
    assert "provenance evidence: 2" in result.stdout
    assert "claim_ids: claim-002" in result.stdout


def test_recall_person_graph_avoids_iter_all_full_scan(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-graph-no-full-scan.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:john": ["John"],
                "person:jane": ["Jane"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John note",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John works with Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane coordinates the project",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    with (
        patch.object(
            EvidenceStore,
            "iter_all",
            side_effect=AssertionError("iter_all should not be used in graph recall"),
        ),
        patch.object(
            ClaimStore,
            "iter_all",
            side_effect=AssertionError("iter_all should not be used in graph recall"),
        ),
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "John",
                "--graph",
                "--db",
                str(db_path),
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["graph_overview"]["related_person_count"] == 1
    assert payload["related_persons"][0]["person_key"] == "person:jane"


def test_recall_person_graph_excludes_ambiguous_fallback_related_persons(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-graph-ambiguous-fallback.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:john": ["John"],
                "person:jane": ["Jane"],
                "person:bob": ["Bob"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John note",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Shared project note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:john", "person:jane", "person:bob"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John coordinated the project",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="relation",
                    entity_key="user.relation.shared_project",
                    content="John coordinated the shared project with teammates",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["recall", "person", "--name", "John", "--graph", "--db", str(db_path), "--format", "json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["graph_overview"] == {
        "related_person_count": 0,
        "direct_relation_count": 0,
        "fallback_relation_count": 0,
        "top_related_person_keys": [],
    }
    assert payload["graph_stats"] == {
        "total_relations": 0,
        "implies": 0,
        "contradicts": 0,
        "related_to": 0,
    }
    assert payload["related_persons"] == []


def test_recall_person_graph_conflict_spotlight_contract(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-graph-conflict.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:john": ["John"],
                "person:jane": ["Jane"],
                "person:bob": ["Bob"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John note",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="Bob note",
                    source="test://ev-003",
                    captured_at="2026-04-18T00:00:02Z",
                    ingested_at="2026-04-18T00:00:02Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John has graph neighbors",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane coordinates the project",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="person_attribute",
                    entity_key="person:bob",
                    content="Bob contradicts the schedule",
                    confidence=0.7,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.95,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:03Z",
                    updated_at="2026-04-18T00:00:03Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    relation_type="CONTRADICTS",
                    confidence=0.82,
                    evidence_ids='["ev-001","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:04Z",
                    updated_at="2026-04-18T00:00:04Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["recall", "person", "--name", "John", "--graph", "--db", str(db_path), "--format", "json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["graph_overview"] == {
        "related_person_count": 2,
        "direct_relation_count": 2,
        "fallback_relation_count": 0,
        "top_related_person_keys": ["person:bob", "person:jane"],
    }
    assert payload["graph_stats"] == {
        "total_relations": 2,
        "implies": 0,
        "contradicts": 1,
        "related_to": 1,
    }
    assert payload["conflict_spotlight"] == {
        "conflict_person_count": 1,
        "top_conflicting_person_keys": ["person:bob"],
        "top_conflicts": [
            {
                "person_key": "person:bob",
                "name": "Bob",
                "relation": "CONTRADICTS",
                "confidence": 0.82,
                "claim_count": 1,
                "evidence_count": 1,
                "related_claim_ids": ["claim-003"],
                "relation_ids": ["rel-002"],
                "evidence_ids": ["ev-001", "ev-003"],
                "inferred_by": ["system"],
                "graph_distance": 1,
                "is_direct": True,
                "used_evidence_people_fallback": False,
                "provenance_evidence_count": 2,
                "relation_count": 1,
                "summary": (
                    "nearest CONTRADICTS relation at distance 1; direct: true; "
                    "evidence_people_fallback: false; 1 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "support_mode": "speculative",
                "support_note": (
                    "Graph relation output is inferred context and should not be treated "
                    "as a grounded fact."
                ),
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-003"],
                    relation_ids=["rel-002"],
                    relation_types=["CONTRADICTS"],
                    path_confidence=0.82,
                ),
            }
        ],
    }
    assert [item["person_key"] for item in payload["related_persons"]] == [
        "person:bob",
        "person:jane",
    ]


def test_recall_person_reports_conflict_detected(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-conflict.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Contradicting note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json="{}",
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="topic:tea",
                    content="Mom dislikes tea",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-conflict-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="CONTRADICTS",
                    confidence=0.9,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(app, ["recall", "person", "--name", "mom", "--db", str(db_path), "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"]["mode"] == "refused"
    assert payload["answer_contract"]["reason_codes"] == ["conflict_detected"]
    assert payload["answer_contract"]["conflict_detected"] is True
    assert payload["answer_contract"]["conflict_receipt"] == {
        "grounded_claim_id": "claim-001",
        "counterparty_claim_id": "claim-002",
        "counterparty_claim": {
            "id": "claim-002",
            "claim_type": "person_attribute",
            "entity_key": "topic:tea",
            "content": "Mom dislikes tea",
            "confidence": 0.8,
            "state": "active",
        },
        "relation_ids": ["rel-conflict-001"],
        "distance": 1,
        "conflict_count": 1,
        "max_confidence": 0.9,
        "summary": "claim-001 conflicts with claim-002 via 1 stored relation(s)",
    }


def test_recall_person_limit_claims_does_not_change_top_level_answer_contract(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-limit-claims-answer-contract.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-grounded",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--db",
                str(db_path),
                "--limit-claims",
                "1",
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert [claim["id"] for claim in payload["claims"]] == ["claim-visible"]
    assert payload["answer_contract"] == {
        "mode": "grounded",
        "reason_codes": [],
        "grounded_claim_ids": ["claim-grounded"],
        "grounded_evidence_ids": ["ev-001"],
        "speculative_claim_ids": [],
        "speculative_notes": [],
        "conflict_detected": False,
        "conflict_receipt": None,
    }


def test_recall_person_graph_preserves_conflict_receipt_without_conflict_spotlight(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-conflict-receipt.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Contradicting note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json="{}",
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="topic:tea",
                    content="Mom dislikes tea",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-conflict-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="CONTRADICTS",
                    confidence=0.9,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["recall", "person", "--name", "mom", "--graph", "--db", str(db_path), "--format", "json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"]["mode"] == "refused"
    assert payload["answer_contract"]["reason_codes"] == ["conflict_detected"]
    assert payload["answer_contract"]["conflict_receipt"] == {
        "grounded_claim_id": "claim-001",
        "counterparty_claim_id": "claim-002",
        "counterparty_claim": {
            "id": "claim-002",
            "claim_type": "person_attribute",
            "entity_key": "topic:tea",
            "content": "Mom dislikes tea",
            "confidence": 0.8,
            "state": "active",
        },
        "relation_ids": ["rel-conflict-001"],
        "distance": 1,
        "conflict_count": 1,
        "max_confidence": 0.9,
        "summary": "claim-001 conflicts with claim-002 via 1 stored relation(s)",
    }
    assert payload["conflict_spotlight"] == {
        "conflict_person_count": 0,
        "top_conflicting_person_keys": [],
        "top_conflicts": [],
    }


def test_recall_person_graph_does_not_append_graph_only_reason_codes_to_conflict_refusal(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-conflict-answer-contract-parity.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {
                "person:mother": ["mom"],
                "person:friend": ["friend"],
            },
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Contradicting note",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:friend"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="Friend note",
                    source="test://ev-003",
                    captured_at="2026-04-18T00:00:02Z",
                    ingested_at="2026-04-18T00:00:02Z",
                    type="text",
                    metadata_json='{"people":["person:friend"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="topic:tea",
                    content="Mom dislikes tea",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="person_attribute",
                    entity_key="person:friend",
                    content="Friend coordinates the project",
                    confidence=0.7,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-conflict-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="CONTRADICTS",
                    confidence=0.9,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:03Z",
                    updated_at="2026-04-18T00:00:03Z",
                ),
                ClaimRelationORM(
                    id="rel-graph-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    relation_type="RELATED_TO",
                    confidence=0.6,
                    evidence_ids='["ev-001","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:04Z",
                    updated_at="2026-04-18T00:00:04Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        ["recall", "person", "--name", "mom", "--graph", "--db", str(db_path), "--format", "json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["answer_contract"]["mode"] == "refused"
    assert payload["answer_contract"]["reason_codes"] == ["conflict_detected"]
    assert payload["related_persons"][0]["support_mode"] == "speculative"
    assert (
        payload["related_persons"][0]["support_note"]
        == "Graph relation output is inferred context and should not be treated as a grounded fact."
    )


def test_recall_person_graph_limit_claims_preserves_top_level_answer_contract(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-limit-claims-answer-contract.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-grounded",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--graph",
                "--db",
                str(db_path),
                "--format",
                "json",
                "--limit-claims",
                "1",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    assert payload["claims_count"] == 1
    assert [claim["id"] for claim in payload["claims"]] == ["claim-visible"]
    assert payload["answer_contract"] == {
        "mode": "grounded",
        "reason_codes": [],
        "grounded_claim_ids": ["claim-grounded"],
        "grounded_evidence_ids": ["ev-001"],
        "speculative_claim_ids": [],
        "speculative_notes": [],
        "conflict_detected": False,
        "conflict_receipt": None,
    }


def test_recall_person_graph_limit_claims_keeps_graph_sidecar_from_full_active_support(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-limit-claims-sidecar.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {"person:mother": ["mom"], "person:friend": ["friend"]},
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Friend likes music",
                    source="test://ev-002",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:friend"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T00:00:03Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-grounded",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-friend",
                    claim_type="person_attribute",
                    entity_key="person:friend",
                    content="Friend likes music",
                    confidence=0.9,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-graph-001",
                    source_claim_id="claim-grounded",
                    target_claim_id="claim-friend",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:04Z",
                    updated_at="2026-04-18T00:00:04Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--graph",
                "--db",
                str(db_path),
                "--format",
                "json",
                "--limit-claims",
                "1",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["claims_count"] == 1
    assert payload["answer_contract"]["grounded_claim_ids"] == ["claim-grounded"]
    assert payload["graph_overview"] == {
        "related_person_count": 1,
        "direct_relation_count": 1,
        "fallback_relation_count": 0,
        "top_related_person_keys": ["person:friend"],
    }
    assert payload["graph_stats"] == {
        "total_relations": 1,
        "implies": 0,
        "contradicts": 0,
        "related_to": 1,
    }
    assert payload["conflict_spotlight"] == {
        "conflict_person_count": 0,
        "top_conflicting_person_keys": [],
        "top_conflicts": [],
    }
    assert payload["related_persons"] == [
        {
            "person_key": "person:friend",
            "name": "friend",
            "relation": "RELATED_TO",
            "confidence": 0.8,
            "claim_count": 1,
            "evidence_count": 1,
            "related_claim_ids": ["claim-friend"],
            "relation_ids": ["rel-graph-001"],
            "evidence_ids": ["ev-001", "ev-002"],
            "inferred_by": ["system"],
            "graph_distance": 1,
            "is_direct": True,
            "used_evidence_people_fallback": False,
            "provenance_evidence_count": 2,
            "relation_count": 1,
            "summary": (
                "nearest RELATED_TO relation at distance 1; direct: true; "
                "evidence_people_fallback: false; 1 stored relation(s); "
                "2 provenance evidence item(s); inferred_by: system"
            ),
            "support_mode": "speculative",
            "support_note": (
                "Graph relation output is inferred context and should not be treated as a "
                "grounded fact."
            ),
            "representative_path": {
                "source_claim_id": "claim-grounded",
                "target_claim_id": "claim-friend",
                "hop_count": 1,
                "path_confidence": 0.8,
                "node_path": ["claim-grounded", "claim-friend"],
                "relation_path": ["RELATED_TO"],
                "relation_ids": ["rel-graph-001"],
                "steps": [
                    {
                        "hop": 1,
                        "from_claim_id": "claim-grounded",
                        "to_claim_id": "claim-friend",
                        "relation_id": "rel-graph-001",
                        "relation_type": "RELATED_TO",
                        "traversal_direction": "forward",
                    }
                ],
                "summary": (
                    "path 1: claim-grounded reaches claim-friend in 1 hops via "
                    "claim-grounded -> claim-friend (RELATED_TO)"
                ),
            },
        }
    ]


def test_recall_person_graph_limit_evidence_keeps_first_and_last_seen_from_full_visible_support(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-limit-evidence-first-last-seen.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(
            session,
            tmp_path,
            {"person:mother": ["mom"], "person:friend": ["friend"]},
        )
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Older mention",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Newer mention",
                    source="test://ev-002",
                    captured_at="2026-04-10T00:00:00Z",
                    ingested_at="2026-04-10T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="Friend likes music",
                    source="test://ev-003",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:friend"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001","ev-002"]',
                    state="active",
                    created_at="2026-04-10T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-friend",
                    claim_type="person_attribute",
                    entity_key="person:friend",
                    content="Friend likes music",
                    confidence=0.9,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-graph-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-friend",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids='["ev-001","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:02Z",
                    updated_at="2026-04-18T00:00:02Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--graph",
                "--db",
                str(db_path),
                "--format",
                "json",
                "--limit-evidence",
                "1",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["mentions_count"] == 2
    assert payload["evidence_count"] == 2
    assert [evidence["id"] for evidence in payload["evidences"]] == ["ev-002"]
    assert payload["evidence_ids"] == ["ev-002"]
    assert payload["first_seen"] == "2026-04-01T00:00:00Z"
    assert payload["last_seen"] == "2026-04-10T00:00:00Z"
    assert payload["graph_overview"] == {
        "related_person_count": 1,
        "direct_relation_count": 1,
        "fallback_relation_count": 0,
        "top_related_person_keys": ["person:friend"],
    }
    assert payload["graph_stats"] == {
        "total_relations": 1,
        "implies": 0,
        "contradicts": 0,
        "related_to": 1,
    }
    assert len(payload["related_persons"]) == 1
    assert payload["related_persons"][0]["person_key"] == "person:friend"


def test_recall_person_graph_show_scores_preserves_base_claim_surface(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-graph-show-scores.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()

    def _inject_scores(*, query, candidates):
        assert query == "mom"
        enriched = []
        for idx, candidate in enumerate(candidates, start=1):
            enriched.append(
                {
                    **candidate,
                    "_rerank_score": 0.9 / idx,
                    "_rerank_debug": {"rank": idx},
                }
            )
        return enriched

    reranker.rerank.side_effect = _inject_scores

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--graph",
                "--show-scores",
                "--db",
                str(db_path),
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 1
    assert payload["claims_count"] == 1
    assert [claim["id"] for claim in payload["claims"]] == ["claim-001"]
    assert payload["claims"][0]["_rerank_score"] == 0.9
    assert payload["claims"][0]["_rerank_debug"] == {"rank": 1}
    assert [evidence["id"] for evidence in payload["evidences"]] == ["ev-001"]


def test_recall_person_show_scores_preserves_non_graph_claim_surface(tmp_path: Path) -> None:
    """--show-scores on non-graph path injects _rerank_score into claims."""
    db_path = tmp_path / "recall-show-scores.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()

    def _inject_scores(*, query, candidates):
        enriched = []
        for idx, candidate in enumerate(candidates, start=1):
            enriched.append(
                {
                    **candidate,
                    "_rerank_score": 0.9 / idx,
                    "_rerank_debug": {"rank": idx},
                }
            )
        return enriched

    reranker.rerank.side_effect = _inject_scores

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--show-scores",
                "--db",
                str(db_path),
                "--no-track-access",
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert len(payload["claims"]) == 1
    assert payload["claims"][0]["id"] == "claim-001"
    assert payload["claims"][0]["_rerank_score"] == 0.9
    assert payload["claims"][0]["_rerank_debug"] == {"rank": 1}


def test_recall_person_json_timeline_contract(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-timeline.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom note one",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Mom note two",
                    source="test://ev-002",
                    captured_at="2026-04-17T09:00:00Z",
                    ingested_at="2026-04-17T09:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom handled tea shopping",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                SessionMemoryORM(
                    id="sm-001",
                    session_id="sess-001",
                    user_id="user:default",
                    content="Temporary memory about mom",
                    memory_type="context",
                    created_at="2026-04-18T10:00:00Z",
                    expires_at="2099-04-18T12:00:00Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--timeline",
            "--include-session",
            "--session-id",
            "sess-001",
            "--user-id",
            "user:default",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["timeline_bucket_count"] == 2
    assert payload["timeline"][0] == {
        "bucket": "2026-04-18",
        "granularity": "day",
        "first_captured_at": "2026-04-18T08:00:00Z",
        "last_captured_at": "2026-04-18T08:00:00Z",
        "evidence_count": 1,
        "evidence_ids": ["ev-001"],
        "claim_ids": ["claim-001"],
        "claim_highlights": ["Mom handled tea shopping"],
        "session_memory_count": 1,
        "session_memory_ids": ["sm-001"],
    }
    assert payload["timeline"][1]["bucket"] == "2026-04-17"


def test_recall_person_graph_includes_session_memory(tmp_path: Path) -> None:
    """--graph --include-session --session-id includes session memories in graph output."""
    db_path = tmp_path / "recall-graph-session.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                SessionMemoryORM(
                    id="sm-001",
                    session_id="sess-001",
                    user_id="user:default",
                    content="Temporary note about mom",
                    memory_type="context",
                    created_at="2026-04-18T10:00:00Z",
                    expires_at="2099-04-18T12:00:00Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--graph",
            "--include-session",
            "--session-id",
            "sess-001",
            "--user-id",
            "user:default",
            "--db",
            str(db_path),
            "--format",
            "json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["session_memory_count"] == 1
    assert len(payload["session_memories"]) == 1
    assert payload["session_memories"][0]["id"] == "sm-001"


def test_recall_person_json_timeline_keeps_claim_anchors_from_full_active_support(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-timeline-limit-claims.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom note one",
                source="test://ev-001",
                captured_at="2026-04-18T08:00:00Z",
                ingested_at="2026-04-18T08:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-hidden",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom handled tea shopping",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--db",
                str(db_path),
                "--timeline",
                "--limit-claims",
                "1",
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert [claim["id"] for claim in payload["claims"]] == ["claim-visible"]
    assert payload["timeline_bucket_count"] == 1
    assert payload["timeline"][0]["claim_ids"] == ["claim-hidden"]
    assert payload["timeline"][0]["claim_highlights"] == ["Mom handled tea shopping"]


def test_recall_person_json_timeline_keeps_session_buckets_from_full_session_support(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-timeline-limit-session-memories.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom note one",
                source="test://ev-001",
                captured_at="2026-04-18T08:00:00Z",
                ingested_at="2026-04-18T08:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                SessionMemoryORM(
                    id="sm-new",
                    session_id="sess-001",
                    user_id="user:default",
                    content="Newest context",
                    memory_type="context",
                    created_at="2026-04-18T10:00:00Z",
                    expires_at="2099-04-18T12:00:00Z",
                ),
                SessionMemoryORM(
                    id="sm-old",
                    session_id="sess-001",
                    user_id="user:default",
                    content="Older context",
                    memory_type="context",
                    created_at="2026-04-17T10:00:00Z",
                    expires_at="2099-04-18T12:00:00Z",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--timeline",
            "--include-session",
            "--session-id",
            "sess-001",
            "--user-id",
            "user:default",
            "--limit-session-memories",
            "1",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["session_memory_count"] == 2
    assert [memory["id"] for memory in payload["session_memories"]] == ["sm-new"]
    assert payload["timeline_bucket_count"] == 2
    assert payload["timeline"][0]["bucket"] == "2026-04-18"
    assert payload["timeline"][0]["session_memory_ids"] == ["sm-new"]
    assert payload["timeline"][1]["bucket"] == "2026-04-17"
    assert payload["timeline"][1]["session_memory_count"] == 1
    assert payload["timeline"][1]["session_memory_ids"] == ["sm-old"]


def test_recall_person_graph_markdown_includes_timeline_section(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-timeline-markdown.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom note one",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom handled tea shopping",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--graph",
            "--timeline",
            "--format",
            "markdown",
        ],
    )

    assert result.exit_code == 0
    assert "## Timeline" in result.stdout
    assert "2026-04-18 (evidence: 1, claims: 1, session: 0)" in result.stdout
    assert "Mom handled tea shopping" in result.stdout


def test_recall_person_graph_markdown_timeline_keeps_claim_anchors_from_full_active_support(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-graph-timeline-limit-claims.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Mom note one",
                source="test://ev-001",
                captured_at="2026-04-18T08:00:00Z",
                ingested_at="2026-04-18T08:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-hidden",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom handled tea shopping",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--db",
                str(db_path),
                "--graph",
                "--timeline",
                "--format",
                "markdown",
                "--limit-claims",
                "1",
            ],
        )

    assert result.exit_code == 0
    assert "## Timeline" in result.stdout
    assert "2026-04-18 (evidence: 1, claims: 1, session: 0)" in result.stdout
    assert "Mom handled tea shopping" in result.stdout
    assert "记忆条目（总支持）**: 2" in result.stdout
    assert "记忆条目（当前展示窗口）**: 1" in result.stdout


def test_recall_person_json_emits_category_suggestions_when_opted_in(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-category-suggestions.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom works on OpenEternal",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Mom mentioned WeChat cleanup",
                    source="test://ev-002",
                    captured_at="2026-04-18T09:00:00Z",
                    ingested_at="2026-04-18T09:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="project",
                    entity_key="user.project.openeternal",
                    content="Mom is working on OpenEternal",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="topic",
                    entity_key="topic:wechat",
                    content="Mom discussed WeChat import quality",
                    confidence=0.85,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="relation",
                    entity_key="user.relation.friendship",
                    content="Unsupported namespace should stay hidden",
                    confidence=0.5,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T09:30:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--suggest-categories",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["category_suggestions"] == [
        {
            "entity_key": "user.project.openeternal",
            "category_type": "project",
            "label": "openeternal",
            "support_claim_ids": ["claim-001"],
            "support_evidence_ids": ["ev-001"],
            "reason": (
                "Supported by active project claims included in this person recall support."
            ),
            "action_hint": (
                "Review with claim show / claim list / evidence show before any "
                "manual category decision; tag evidence remains for people correction only."
            ),
            "support_claim_count": 1,
            "support_evidence_count": 1,
        },
        {
            "entity_key": "topic:wechat",
            "category_type": "topic",
            "label": "wechat",
            "support_claim_ids": ["claim-002"],
            "support_evidence_ids": ["ev-002"],
            "reason": ("Supported by active topic claims included in this person recall support."),
            "action_hint": (
                "Review with claim show / claim list / evidence show before any "
                "manual category decision; tag evidence remains for people correction only."
            ),
            "support_claim_count": 1,
            "support_evidence_count": 1,
        },
    ]


def test_recall_person_json_category_suggestions_keep_support_from_full_active_claims(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "recall-category-suggestions-limit-claims.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom works on OpenEternal",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Mom mentioned WeChat cleanup",
                    source="test://ev-002",
                    captured_at="2026-04-18T09:00:00Z",
                    ingested_at="2026-04-18T09:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Visible but unsupported claim",
                    confidence=0.99,
                    evidence_ids='["ev-missing"]',
                    state="active",
                    created_at="2026-04-18T10:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-project",
                    claim_type="project",
                    entity_key="user.project.openeternal",
                    content="Mom is working on OpenEternal",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-topic",
                    claim_type="topic",
                    entity_key="topic:wechat",
                    content="Mom discussed WeChat import quality",
                    confidence=0.94,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    reranker = MagicMock()
    reranker.rerank.side_effect = lambda *, query, candidates: candidates

    with patch(
        "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
        return_value=reranker,
    ):
        result = runner.invoke(
            app,
            [
                "recall",
                "person",
                "--name",
                "mom",
                "--db",
                str(db_path),
                "--suggest-categories",
                "--limit-claims",
                "1",
                "--format",
                "json",
            ],
        )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert [claim["id"] for claim in payload["claims"]] == ["claim-visible"]
    assert payload["category_suggestions"] == [
        {
            "entity_key": "user.project.openeternal",
            "category_type": "project",
            "label": "openeternal",
            "support_claim_ids": ["claim-project"],
            "support_evidence_ids": ["ev-001"],
            "reason": (
                "Supported by active project claims included in this person recall support."
            ),
            "action_hint": (
                "Review with claim show / claim list / evidence show before any "
                "manual category decision; tag evidence remains for people correction only."
            ),
            "support_claim_count": 1,
            "support_evidence_count": 1,
        },
        {
            "entity_key": "topic:wechat",
            "category_type": "topic",
            "label": "wechat",
            "support_claim_ids": ["claim-topic"],
            "support_evidence_ids": ["ev-002"],
            "reason": ("Supported by active topic claims included in this person recall support."),
            "action_hint": (
                "Review with claim show / claim list / evidence show before any "
                "manual category decision; tag evidence remains for people correction only."
            ),
            "support_claim_count": 1,
            "support_evidence_count": 1,
        },
    ]


def test_recall_person_graph_markdown_includes_category_suggestions(tmp_path: Path) -> None:
    db_path = tmp_path / "recall-category-suggestions-markdown.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:mother": ["mom"]})
        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom works on OpenEternal",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="project",
                    entity_key="user.project.openeternal",
                    content="Mom is working on OpenEternal",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "mom",
            "--db",
            str(db_path),
            "--graph",
            "--format",
            "markdown",
            "--suggest-categories",
        ],
    )

    assert result.exit_code == 0
    assert "## Category Suggestions" in result.stdout


def test_recall_person_rejects_missing_db_with_clean_error(tmp_path: Path) -> None:
    missing_db = str(tmp_path / "nonexistent.db")
    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "test",
            "--db",
            missing_db,
            "--no-track-access",
        ],
    )

    assert result.exit_code != 0
    # Must not leak internal filesystem paths or raw tracebacks
    assert "Traceback" not in result.stderr
    assert "FileNotFoundError" not in result.stderr
    combined = (result.output + result.stderr).lower()
    assert "database not found" in combined


def test_recall_person_rejects_limit_claims_zero(tmp_path: Path) -> None:
    db_path = tmp_path / "limit-zero.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "test",
            "--db",
            str(db_path),
            "--limit-claims",
            "0",
        ],
    )

    assert result.exit_code != 0


def test_recall_person_rejects_markdown_format_without_graph(tmp_path: Path) -> None:
    """--format markdown requires --graph."""
    db_path = tmp_path / "md-no-graph.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "test",
            "--db",
            str(db_path),
            "--format",
            "markdown",
            "--no-track-access",
        ],
    )

    assert result.exit_code != 0


def test_recall_person_rejects_unknown_person_with_clean_error(tmp_path: Path) -> None:
    """Person not in alias map should produce a clean error, not a traceback."""
    db_path = tmp_path / "no-alias.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "UnknownPerson",
            "--db",
            str(db_path),
            "--no-track-access",
        ],
    )

    assert result.exit_code == 1
    assert "Traceback" not in result.stderr
    combined = (result.output + result.stderr).lower()
    assert "person not found" in combined


def test_recall_person_rejects_corrupt_db_with_clean_error(tmp_path: Path) -> None:
    """Corrupt DB file should produce a clean error, not a raw traceback."""
    corrupt_db = tmp_path / "corrupt.db"
    corrupt_db.write_bytes(b"not a real sqlite database")

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "test",
            "--db",
            str(corrupt_db),
        ],
    )

    assert result.exit_code != 0
    assert "Traceback" not in result.stderr


def test_recall_person_period_summary_rejects_graph_combination(tmp_path: Path) -> None:
    """--period-summary cannot be combined with --graph."""
    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "test",
            "--period-summary",
            "--graph",
        ],
    )

    assert result.exit_code != 0
    combined = (result.output + result.stderr).lower()
    assert "cannot be combined" in combined


def test_recall_person_period_summary_help_describes_feature() -> None:
    result = runner.invoke(app, ["recall", "person", "--help"])

    assert result.exit_code == 0
    assert "--period-summary" in result.output
    assert "OperationalError" not in result.stderr


def test_recall_overview_json_output(tmp_path: Path) -> None:
    """recall overview --format json returns valid JSON with answer_contract."""
    db_path = tmp_path / "recall-overview-json.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:alice": ["Alice"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="Alice visited Paris",
                source="test://ev-001",
                captured_at="2026-03-15T00:00:00Z",
                ingested_at="2026-03-15T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:alice"]}',
                is_deleted=0,
            )
        )
        session.add(
            ClaimORM(
                id="cl-001",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice visited Paris",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-03-15T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.add(
            ClaimORM(
                id="cl-002",
                claim_type="fact",
                entity_key="topic:travel",
                content="User went on a trip",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-03-16T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--format",
            "json",
            "--db",
            str(db_path),
            "--since",
            "2026-01-01",
            "--until",
            "2026-12-31",
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert "answer_contract" in payload
    assert "person_activity" in payload
    assert "top_topics" in payload
    assert "key_events" in payload
    assert "daily_trend" in payload
    assert isinstance(payload["daily_trend"], list)
    assert len(payload["daily_trend"]) == 2
    assert payload["daily_trend"][0][0] == "2026-03-15"
    assert payload["daily_trend"][0][1] == 1
    assert payload["daily_trend"][1][0] == "2026-03-16"
    assert payload["daily_trend"][1][1] == 1
    assert payload["person_count"] == 1
    assert payload["claim_count"] == 2
    assert payload["answer_contract"]["mode"] == "grounded"
    assert payload["person_activity"][0]["person_key"] == "person:alice"
    assert payload["top_topics"][0]["topic_key"] == "topic:travel"


def test_recall_overview_markdown_output(tmp_path: Path) -> None:
    """recall overview --format markdown returns readable output."""
    db_path = tmp_path / "recall-overview-md.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="cl-001",
                claim_type="event",
                entity_key="person:bob",
                content="Bob attended a conference",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-10T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--format",
            "markdown",
            "--db",
            str(db_path),
            "--since",
            "2026-01-01",
            "--until",
            "2026-12-31",
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Period Overview" in result.stdout
    assert "Answer Contract" in result.stdout
    assert "Person Activity" in result.stdout
    assert "Key Events" in result.stdout
    assert "Daily Activity Trend" in result.stdout
    assert "2026-04-10" in result.stdout


def test_recall_overview_daily_trend_aggregation(tmp_path: Path) -> None:
    """recall overview daily_trend aggregates multiple claims on the same day."""
    db_path = tmp_path / "recall-overview-daily.db"
    session = open_session(str(db_path))
    try:
        for i in range(3):
            session.add(
                ClaimORM(
                    id=f"cl-day-00{i}",
                    claim_type="fact",
                    entity_key="person:alice",
                    content=f"Alice fact {i}",
                    confidence=0.8,
                    evidence_ids="[]",
                    state="active",
                    created_at="2026-05-01T10:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.add(
            ClaimORM(
                id="cl-day-003",
                claim_type="event",
                entity_key="person:alice",
                content="Alice event next day",
                confidence=0.7,
                evidence_ids="[]",
                state="active",
                created_at="2026-05-02T12:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--format",
            "json",
            "--db",
            str(db_path),
            "--since",
            "2026-01-01",
            "--until",
            "2026-12-31",
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    trend = payload["daily_trend"]
    assert len(trend) == 2
    assert trend[0] == ["2026-05-01", 3]
    assert trend[1] == ["2026-05-02", 1]


def test_recall_topic_json_output(tmp_path: Path) -> None:
    """recall topic --format json returns valid JSON with answer_contract."""
    db_path = tmp_path / "recall-topic-json.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="cl-t-001",
                claim_type="fact",
                entity_key="topic:python",
                content="User learned Python",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-03-15T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "topic",
            "--topic",
            "python",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["topic"] == "python"
    assert "answer_contract" in payload
    assert "claims" in payload
    assert "evidence_ids" in payload


def test_recall_topic_markdown_output(tmp_path: Path) -> None:
    """recall topic --format markdown returns readable output."""
    db_path = tmp_path / "recall-topic-md.db"
    session = open_session(str(db_path))
    try:
        session.add(
            ClaimORM(
                id="cl-t-002",
                claim_type="event",
                entity_key="user.project.ai_tool",
                content="User building AI tool",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-10T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "topic",
            "--topic",
            "ai_tool",
            "--format",
            "markdown",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Topic Recall" in result.stdout
    assert "Answer Contract" in result.stdout


def test_recall_topic_since_filters_claims(tmp_path: Path) -> None:
    """recall topic --since should filter out claims before the date."""
    db_path = tmp_path / "recall-topic-since.db"
    session = open_session(str(db_path))
    try:
        for cid, created in [
            ("cl-ts-001", "2026-01-15T00:00:00Z"),
            ("cl-ts-002", "2026-03-15T00:00:00Z"),
            ("cl-ts-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="topic:python",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "topic",
            "--topic",
            "python",
            "--since",
            "2026-03-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    claim_ids = [c["id"] for c in payload["claims"]]
    assert "cl-ts-001" not in claim_ids
    assert "cl-ts-002" in claim_ids
    assert "cl-ts-003" in claim_ids


def test_recall_topic_until_filters_claims(tmp_path: Path) -> None:
    """recall topic --until should filter out claims after the date."""
    db_path = tmp_path / "recall-topic-until.db"
    session = open_session(str(db_path))
    try:
        for cid, created in [
            ("cl-tu-001", "2026-01-15T00:00:00Z"),
            ("cl-tu-002", "2026-03-15T00:00:00Z"),
            ("cl-tu-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="topic:python",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "topic",
            "--topic",
            "python",
            "--until",
            "2026-04-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    claim_ids = [c["id"] for c in payload["claims"]]
    assert "cl-tu-001" in claim_ids
    assert "cl-tu-002" in claim_ids
    assert "cl-tu-003" not in claim_ids


def test_recall_topic_since_until_combined(tmp_path: Path) -> None:
    """recall topic --since + --until should narrow to the window."""
    db_path = tmp_path / "recall-topic-window.db"
    session = open_session(str(db_path))
    try:
        for cid, created in [
            ("cl-tw-001", "2026-01-15T00:00:00Z"),
            ("cl-tw-002", "2026-03-15T00:00:00Z"),
            ("cl-tw-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="topic:python",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "topic",
            "--topic",
            "python",
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 1
    assert payload["claims"][0]["id"] == "cl-tw-002"


def _seed_person_claims_with_dates(db_path: str) -> None:
    """Seed 3 person claims at different dates for temporal filtering tests."""
    session = open_session(db_path)
    try:
        _import_aliases(session, Path(db_path).parent, {"person:alice": ["Alice"]})
        for cid, created in [
            ("cl-ov-001", "2026-01-15T00:00:00Z"),
            ("cl-ov-002", "2026-03-15T00:00:00Z"),
            ("cl-ov-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="person:alice",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


def test_recall_overview_since_filters_claims(tmp_path: Path) -> None:
    """recall overview --since should filter out claims before the date."""
    db_path = tmp_path / "recall-overview-since.db"
    _seed_person_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--since",
            "2026-03-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    pa = payload["person_activity"]
    assert len(pa) == 1
    assert pa[0]["person_key"] == "person:alice"
    assert "cl-ov-001" not in pa[0]["claim_ids"]
    assert "cl-ov-002" in pa[0]["claim_ids"]
    assert "cl-ov-003" in pa[0]["claim_ids"]


def test_recall_overview_until_filters_claims(tmp_path: Path) -> None:
    """recall overview --until should filter out claims after the date."""
    db_path = tmp_path / "recall-overview-until.db"
    _seed_person_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--until",
            "2026-04-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    pa = payload["person_activity"]
    assert len(pa) == 1
    assert "cl-ov-001" in pa[0]["claim_ids"]
    assert "cl-ov-002" in pa[0]["claim_ids"]
    assert "cl-ov-003" not in pa[0]["claim_ids"]


def test_recall_overview_since_until_combined(tmp_path: Path) -> None:
    """recall overview --since + --until should narrow to the window."""
    db_path = tmp_path / "recall-overview-window.db"
    _seed_person_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 1
    pa = payload["person_activity"]
    assert len(pa) == 1
    assert pa[0]["claim_ids"] == ["cl-ov-002"]


def _seed_period_summary_with_dates(db_path: str, tmp_path: Path) -> None:
    """Seed evidence + claims at different months for period summary temporal tests."""
    session = open_session(db_path)
    try:
        _import_aliases(session, tmp_path, {"person:alice": ["Alice"]})
        for eid, cid, created in [
            ("ev-ps-001", "cl-ps-001", "2026-01-15T00:00:00Z"),
            ("ev-ps-002", "cl-ps-002", "2026-03-15T00:00:00Z"),
            ("ev-ps-003", "cl-ps-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                EvidenceORM(
                    id=eid,
                    content=f"Evidence {eid}",
                    source=f"test://{eid}",
                    captured_at=created,
                    ingested_at=created,
                    type="text",
                    metadata_json='{"people":["person:alice"]}',
                    is_deleted=0,
                )
            )
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="person:alice",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids=json.dumps([eid]),
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


def test_recall_person_period_summary_since_filters(tmp_path: Path) -> None:
    """recall person --period-summary --since should filter out claims before the month."""
    db_path = tmp_path / "period-summary-since.db"
    _seed_period_summary_with_dates(str(db_path), tmp_path)

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--period-summary",
            "--since",
            "2026-02-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    assert "cl-ps-001" not in payload["claim_ids"]
    assert "cl-ps-002" in payload["claim_ids"]
    assert "cl-ps-003" in payload["claim_ids"]


def test_recall_person_period_summary_until_filters(tmp_path: Path) -> None:
    """recall person --period-summary --until should filter out claims after the month."""
    db_path = tmp_path / "period-summary-until.db"
    _seed_period_summary_with_dates(str(db_path), tmp_path)

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--period-summary",
            "--until",
            "2026-04-01",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 2
    assert "cl-ps-001" in payload["claim_ids"]
    assert "cl-ps-002" in payload["claim_ids"]
    assert "cl-ps-003" not in payload["claim_ids"]


def test_recall_person_period_summary_since_until_combined(tmp_path: Path) -> None:
    """recall person --period-summary --since + --until should narrow to the window."""
    db_path = tmp_path / "period-summary-window.db"
    _seed_period_summary_with_dates(str(db_path), tmp_path)

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--period-summary",
            "--since",
            "2026-02-01",
            "--until",
            "2026-04-30",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 1
    assert payload["claim_ids"] == ["cl-ps-002"]


def test_recall_overview_empty_state(tmp_path: Path) -> None:
    """recall overview with no claims returns refused or speculative mode."""
    db_path = tmp_path / "recall-overview-empty.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["claim_count"] == 0
    assert payload["person_activity"] == []
    assert payload["answer_contract"]["mode"] in ("refused", "speculative")


def test_recall_overview_markdown_with_since(tmp_path: Path) -> None:
    """recall overview --format markdown --since should produce filtered markdown."""
    db_path = tmp_path / "recall-overview-md-since.db"
    _seed_person_claims_with_dates(str(db_path))

    result = runner.invoke(
        app,
        [
            "recall",
            "overview",
            "--since",
            "2026-03-01",
            "--format",
            "markdown",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Period Overview" in result.output
    assert "**Claims**: 2" in result.output
    assert "Answer Contract" in result.output


def test_recall_person_period_summary_markdown_output(tmp_path: Path) -> None:
    """recall person --period-summary --format markdown returns readable output."""
    db_path = tmp_path / "period-summary-md.db"
    _seed_period_summary_with_dates(str(db_path), tmp_path)

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--period-summary",
            "--format",
            "markdown",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Period Summary" in result.output
    assert "Alice" in result.output
    assert "Answer Contract" in result.output


def test_recall_person_period_summary_markdown_with_since(tmp_path: Path) -> None:
    """recall person --period-summary --format markdown --since should produce filtered markdown."""
    db_path = tmp_path / "period-summary-md-since.db"
    _seed_period_summary_with_dates(str(db_path), tmp_path)

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--period-summary",
            "--since",
            "2026-02-01",
            "--format",
            "markdown",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Period Summary" in result.output
    assert "Alice" in result.output
    assert "**Claims**: 2" in result.output


def test_recall_person_graph_markdown_with_since(tmp_path: Path) -> None:
    """recall person --graph --format markdown --since should produce filtered output."""
    db_path = tmp_path / "recall-graph-md-since.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:alice": ["Alice"]})
        for eid, cid, created in [
            ("ev-gm-001", "cl-gm-001", "2026-01-15T00:00:00Z"),
            ("ev-gm-002", "cl-gm-002", "2026-03-15T00:00:00Z"),
            ("ev-gm-003", "cl-gm-003", "2026-05-15T00:00:00Z"),
        ]:
            session.add(
                EvidenceORM(
                    id=eid,
                    content=f"Evidence {eid}",
                    source=f"test://{eid}",
                    captured_at=created,
                    ingested_at=created,
                    type="text",
                    metadata_json='{"people":["person:alice"]}',
                    is_deleted=0,
                )
            )
            session.add(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key="person:alice",
                    content=f"Claim {cid}",
                    confidence=0.9,
                    evidence_ids=json.dumps([eid]),
                    state="active",
                    created_at=created,
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Alice",
            "--graph",
            "--since",
            "2026-03-01",
            "--format",
            "markdown",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert "Alice" in result.output
    assert "Answer Contract" in result.output


def test_recall_person_min_confidence_filter(tmp_path: Path) -> None:
    """--min-confidence should exclude low-confidence claims."""
    db_path = tmp_path / "test.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:test": ["Test"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="test evidence",
                type="text",
                source="test://ev-001",
                captured_at="2024-01-01T00:00:00Z",
                metadata_json='{"people": ["person:test"]}',
            )
        )
        session.add(
            ClaimORM(
                id="cl-high",
                entity_key="person:test",
                claim_type="fact",
                content="high confidence claim",
                confidence=0.9,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-01T00:00:00Z",
                memory_level="working",
            )
        )
        session.add(
            ClaimORM(
                id="cl-low",
                entity_key="person:test",
                claim_type="fact",
                content="low confidence claim",
                confidence=0.2,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-01T00:00:00Z",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Test",
            "--min-confidence",
            "0.5",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    data = json.loads(result.output)
    claim_ids = [c["id"] for c in data["claims"]]
    assert "cl-high" in claim_ids
    assert "cl-low" not in claim_ids


def test_recall_person_claim_type_filter(tmp_path: Path) -> None:
    """--claim-type should only include claims of the specified type."""
    db_path = tmp_path / "test.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:test": ["Test"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="test evidence",
                type="text",
                source="test://ev-001",
                captured_at="2024-01-01T00:00:00Z",
                metadata_json='{"people": ["person:test"]}',
            )
        )
        session.add(
            ClaimORM(
                id="cl-fact",
                entity_key="person:test",
                claim_type="fact",
                content="a fact claim",
                confidence=0.9,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-01T00:00:00Z",
                memory_level="working",
            )
        )
        session.add(
            ClaimORM(
                id="cl-pref",
                entity_key="person:test",
                claim_type="preference",
                content="a preference claim",
                confidence=0.9,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-02T00:00:00Z",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Test",
            "--claim-type",
            "fact",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    data = json.loads(result.output)
    claim_ids = [c["id"] for c in data["claims"]]
    assert "cl-fact" in claim_ids
    assert "cl-pref" not in claim_ids


def test_recall_person_combined_filter(tmp_path: Path) -> None:
    """--min-confidence and --claim-type together should both apply."""
    db_path = tmp_path / "test.db"
    session = open_session(str(db_path))
    try:
        _import_aliases(session, tmp_path, {"person:test": ["Test"]})
        session.add(
            EvidenceORM(
                id="ev-001",
                content="test evidence",
                type="text",
                source="test://ev-001",
                captured_at="2024-01-01T00:00:00Z",
                metadata_json='{"people": ["person:test"]}',
            )
        )
        # high confidence fact
        session.add(
            ClaimORM(
                id="cl-1",
                entity_key="person:test",
                claim_type="fact",
                content="high fact",
                confidence=0.9,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-01T00:00:00Z",
                memory_level="working",
            )
        )
        # low confidence fact
        session.add(
            ClaimORM(
                id="cl-2",
                entity_key="person:test",
                claim_type="fact",
                content="low fact",
                confidence=0.2,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-02T00:00:00Z",
                memory_level="working",
            )
        )
        # high confidence preference
        session.add(
            ClaimORM(
                id="cl-3",
                entity_key="person:test",
                claim_type="preference",
                content="high pref",
                confidence=0.8,
                state="active",
                evidence_ids='["ev-001"]',
                created_at="2024-01-03T00:00:00Z",
                memory_level="working",
            )
        )
        session.commit()
    finally:
        session.close()

    result = runner.invoke(
        app,
        [
            "recall",
            "person",
            "--name",
            "Test",
            "--min-confidence",
            "0.5",
            "--claim-type",
            "fact",
            "--format",
            "json",
            "--db",
            str(db_path),
        ],
    )

    assert result.exit_code == 0, result.stderr
    data = json.loads(result.output)
    claim_ids = [c["id"] for c in data["claims"]]
    assert claim_ids == ["cl-1"]
