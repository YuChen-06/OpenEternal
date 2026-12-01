from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from openeternal.core.recall.person_card import PersonCardService
from openeternal.core.recall.person_card_graph import PersonCardGraphBuilder, PersonGraphVisualizer
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import (
    Base,
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    MemoryLevelTransitionORM,
    SessionMemoryORM,
)

GRAPH_SUPPORT_NOTE = (
    "Graph relation output is inferred context and should not be treated as a grounded fact."
)


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    return factory()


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


def test_person_card_from_session_uses_canonical_display_name(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=[],
        )
        card = service.build_person_card(name="mom")

        assert card.person_key == "person:mother"
        assert card.display_name == "妈妈"
    finally:
        session.close()


def test_person_card_graph_builder_preserves_person_keys_and_display_names(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John likes Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane works with John",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    updated_at="2026-04-02T00:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build("John")
        payload = PersonGraphVisualizer.to_dict(card)

        assert card.person_key == "person:john"
        assert payload["person_key"] == "person:john"
        assert payload["name"] == "John"
        assert payload["claim_count"] == 1
        assert payload["claims_count"] == 1
        assert [claim["id"] for claim in payload["claims"]] == ["claim-001"]
        assert [evidence["id"] for evidence in payload["evidences"]] == ["ev-001"]
        assert payload["evidence_count"] == 1
        assert payload["evidence_ids"] == ["ev-001"]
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
        assert payload["related_persons"] == [
            {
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
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002"],
                    relation_ids=["rel-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.7,
                ),
            }
        ]
        markdown = PersonGraphVisualizer.to_markdown(card)
        assert "claims: 1" in markdown
        assert "person:jane" in markdown
        assert "stored relations: 1" in markdown
        assert "provenance evidence: 2" in markdown
        assert "inferred_by: system" in markdown
        assert "support_mode: speculative" in markdown
        assert "summary: nearest RELATED_TO relation at distance 1" in markdown
        assert "claim_ids: claim-002" in markdown
        assert "representative_path: claim-001 -> claim-002" in markdown
        assert "## 图谱概览" in markdown
        assert "## 冲突聚焦" in markdown
        assert "暂无冲突聚焦结果" in markdown
        assert "Top Related Persons: person:jane" in markdown
    finally:
        session.close()


def test_person_card_graph_builder_keeps_conflict_receipt_separate_from_conflict_spotlight(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["Mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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

        card = PersonCardGraphBuilder(session).build("Mom")
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["answer_contract"]["mode"] == "refused"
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
        assert payload["conflict_spotlight"] == {
            "conflict_person_count": 0,
            "top_conflicting_person_keys": [],
            "top_conflicts": [],
        }
        markdown = PersonGraphVisualizer.to_markdown(card)
        assert "conflict_receipt: claim-001 vs claim-002 via rel-conflict-001" in markdown
        assert "conflict_counterparty_claim: Mom dislikes tea" in markdown
    finally:
        session.close()


def test_person_card_graph_builder_does_not_append_graph_reason_codes_to_conflict_refusal(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:mother": ["Mom"],
                    "person:friend": ["Friend"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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
                    confidence=0.7,
                    evidence_ids='["ev-001","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-18T00:00:04Z",
                    updated_at="2026-04-18T00:00:04Z",
                ),
            ]
        )
        session.commit()

        card = PersonCardGraphBuilder(session).build("Mom")
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["answer_contract"]["mode"] == "refused"
        assert payload["answer_contract"]["reason_codes"] == ["conflict_detected"]
        assert payload["related_persons"][0]["support_mode"] == "speculative"
        assert payload["related_persons"][0]["support_note"] == GRAPH_SUPPORT_NOTE
    finally:
        session.close()


def test_person_card_graph_builder_keeps_answer_contract_when_supporting_claim_is_truncated(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["Mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = PersonCardGraphBuilder(session).build("Mom", limit_claims=1)
        payload = PersonGraphVisualizer.to_dict(card)

        assert [claim["id"] for claim in card.claims] == ["claim-visible"]
        assert card.claim_count == 2
        assert payload["claims_count"] == 1
        assert payload["claim_count"] == 2
        assert [claim["id"] for claim in payload["claims"]] == ["claim-visible"]
        markdown = PersonGraphVisualizer.to_markdown(card)
        assert "记忆条目（总支持）**: 2" in markdown
        assert "记忆条目（当前展示窗口）**: 1" in markdown
        assert payload["answer_contract"]["mode"] == "grounded"
        assert payload["answer_contract"]["grounded_claim_ids"] == ["claim-grounded"]
        assert payload["answer_contract"]["grounded_evidence_ids"] == ["ev-001"]
    finally:
        session.close()


def test_person_card_graph_builder_limit_claims_keeps_graph_sidecar_from_full_active_support(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:mother": ["Mom"],
                    "person:friend": ["Friend"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = PersonCardGraphBuilder(session).build("Mom", limit_claims=1)
        payload = PersonGraphVisualizer.to_dict(card)

        assert [claim["id"] for claim in card.claims] == ["claim-visible"]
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
        assert payload["related_persons"] == [
            {
                "person_key": "person:friend",
                "name": "Friend",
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
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-grounded", "claim-friend"],
                    relation_ids=["rel-graph-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.8,
                ),
            }
        ]
    finally:
        session.close()


def test_person_card_graph_builder_limit_claims_keeps_conflict_spotlight_from_full_active_support(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:bob": ["Bob"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John likes tea",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="Bob hates tea",
                    source="test://ev-003",
                    captured_at="2026-04-18T00:00:01Z",
                    ingested_at="2026-04-18T00:00:01Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-visible",
                    claim_type="person_attribute",
                    entity_key="person:john",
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
                    entity_key="person:john",
                    content="John likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:01Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-bob",
                    claim_type="person_attribute",
                    entity_key="person:bob",
                    content="Bob hates tea",
                    confidence=0.7,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-18T00:00:02Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-contradicts-001",
                    source_claim_id="claim-grounded",
                    target_claim_id="claim-bob",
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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = PersonCardGraphBuilder(session).build("John", limit_claims=1)
        payload = PersonGraphVisualizer.to_dict(card)

        assert [claim["id"] for claim in card.claims] == ["claim-visible"]
        assert payload["claims_count"] == 1
        assert payload["graph_stats"] == {
            "total_relations": 1,
            "implies": 0,
            "contradicts": 1,
            "related_to": 0,
        }
        assert payload["conflict_spotlight"]["conflict_person_count"] == 1
        assert payload["conflict_spotlight"]["top_conflicting_person_keys"] == ["person:bob"]
        conflict = payload["conflict_spotlight"]["top_conflicts"][0]
        assert conflict["person_key"] == "person:bob"
        assert conflict["relation"] == "CONTRADICTS"
        assert conflict["related_claim_ids"] == ["claim-bob"]
    finally:
        session.close()


def test_person_card_graph_builder_limit_evidence_keeps_first_last_seen_from_full_support(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["Mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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
            ]
        )
        session.commit()

        card = PersonCardGraphBuilder(session).build("Mom", limit_evidence=1)
        payload = PersonGraphVisualizer.to_dict(card)

        assert card.evidence_count == 2
        assert card.mentions_count == 2
        assert payload["mentions_count"] == 2
        assert payload["evidence_count"] == 2
        assert payload["evidence_ids"] == ["ev-002"]
        assert payload["first_seen"] == "2026-04-01T00:00:00Z"
        assert payload["last_seen"] == "2026-04-10T00:00:00Z"
        base_card = PersonCardService.from_session_for_person(
            session=session,
            name="Mom",
        ).build_person_card(name="Mom", limit_evidence=1)
        assert payload["evidence_count"] == base_card.evidence_count
    finally:
        session.close()


def test_person_card_graph_builder_limit_evidence_keeps_graph_sidecar_from_full_visible_support(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:mother": ["Mom"],
                    "person:friend": ["Friend"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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
                    id="claim-mother",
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
                    source_claim_id="claim-mother",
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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = PersonCardGraphBuilder(session).build("Mom", limit_evidence=1)
        payload = PersonGraphVisualizer.to_dict(card)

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
        assert payload["related_persons"][0]["relation"] == "RELATED_TO"
    finally:
        session.close()


def test_person_card_graph_builder_combined_limit_claims_and_evidence_keeps_graph_sidecar(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:mother": ["Mom"],
                    "person:friend": ["Friend"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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
                    id="ev-001b",
                    content="Mom also likes coffee",
                    source="test://ev-001b",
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
                    evidence_ids='["ev-001","ev-001b"]',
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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            card = PersonCardGraphBuilder(session).build(
                "Mom",
                limit_claims=1,
                limit_evidence=1,
            )
        payload = PersonGraphVisualizer.to_dict(card)

        # Display window truncated
        assert [c["id"] for c in card.claims] == ["claim-visible"]
        assert payload["claims_count"] == 1

        # Graph sidecar uses full eligible set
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
    finally:
        session.close()


def test_person_card_graph_builder_returns_frozen_graph_card_and_relations(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John and Jane collaborated on launch prep",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john","person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane helped John with delivery risk review",
                    source="test://ev-002",
                    captured_at="2026-04-18T09:00:00Z",
                    ingested_at="2026-04-18T09:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john","person:jane"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John coordinated launch prep",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane reviewed launch risks with John",
                    confidence=0.85,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T09:30:00Z",
                    updated_at="2026-04-18T09:30:00Z",
                ),
            ]
        )
        session.commit()

        card = PersonCardGraphBuilder(session).build("John")

        with pytest.raises(FrozenInstanceError):
            card.name = "Jane"

        relation = card.related_persons[0]
        with pytest.raises(FrozenInstanceError):
            relation.target_person = "Someone Else"
    finally:
        session.close()


def test_person_card_graph_builder_deep_freezes_nested_graph_collections(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="John and Jane collaborated on launch prep",
                    source="test://ev-001",
                    captured_at="2026-04-18T08:00:00Z",
                    ingested_at="2026-04-18T08:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john","person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="Jane helped John with delivery risk review",
                    source="test://ev-002",
                    captured_at="2026-04-18T09:00:00Z",
                    ingested_at="2026-04-18T09:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john","person:jane"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John coordinated launch prep",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T08:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane reviewed launch risks with John",
                    confidence=0.85,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-18T09:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimRelationORM(
                    id="rel-001",
                    source_claim_id="claim-001",
                    target_claim_id="claim-002",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids='["ev-001","ev-002"]',
                    inferred_by="system",
                    created_at="2026-04-18T09:30:00Z",
                    updated_at="2026-04-18T09:30:00Z",
                ),
            ]
        )
        session.commit()

        card = PersonCardGraphBuilder(session).build("John")
        relation = card.related_persons[0]

        with pytest.raises(AttributeError):
            card.related_persons.append(relation)  # type: ignore[attr-defined]

        with pytest.raises(AttributeError):
            relation.related_claim_ids.append("claim-999")  # type: ignore[attr-defined]

        with pytest.raises(TypeError):
            card.claims[0]["id"] = "claim-mutated"

        with pytest.raises(TypeError):
            card.graph_overview["related_person_count"] = 99

        with pytest.raises(AttributeError):
            card.graph_overview["top_related_person_keys"].append("person:other")  # type: ignore[attr-defined]

        payload = PersonGraphVisualizer.to_dict(card)
        assert isinstance(payload["claims"], list)
        assert isinstance(payload["claims"][0], dict)
        assert isinstance(payload["graph_overview"], dict)
        assert isinstance(payload["related_persons"][0]["related_claim_ids"], list)
        assert payload["claims"][0]["id"] == "claim-001"
        assert payload["graph_overview"]["related_person_count"] == 1
        assert payload["related_persons"][0]["related_claim_ids"] == ["claim-002"]
        asdict_payload = asdict(card)
        assert asdict_payload["claims"][0]["id"] == "claim-001"
        assert asdict_payload["graph_overview"]["top_related_person_keys"] == ("person:jane",)
        copied = deepcopy(card)
        assert copied.graph_overview["top_related_person_keys"] == ("person:jane",)
        with pytest.raises(TypeError):
            copied.graph_overview["related_person_count"] = 99
    finally:
        session.close()


def test_person_card_graph_builder_falls_back_to_evidence_people_for_non_person_claim_keys(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane", "person:john", "person:jane"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John discussed project work.",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="relation",
                    entity_key="user.relation.project_collab",
                    content="The user collaborates with Jane on the project.",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    updated_at="2026-04-02T00:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build("John")
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["graph_overview"] == {
            "related_person_count": 1,
            "direct_relation_count": 1,
            "fallback_relation_count": 1,
            "top_related_person_keys": ["person:jane"],
        }
        assert payload["graph_stats"] == {
            "total_relations": 1,
            "implies": 0,
            "contradicts": 0,
            "related_to": 1,
        }
        assert payload["related_persons"] == [
            {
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
                "used_evidence_people_fallback": True,
                "provenance_evidence_count": 2,
                "relation_count": 1,
                "summary": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: true; 1 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "support_mode": "speculative",
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002"],
                    relation_ids=["rel-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.7,
                ),
            }
        ]
    finally:
        session.close()


def test_person_card_graph_builder_skips_ambiguous_fallback_people_for_non_person_claim_keys(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                    "person:bob": ["Bob"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="shared evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john", "person:jane", "person:bob"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John discussed project work.",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="relation",
                    entity_key="user.relation.shared_project",
                    content="John collaborated with teammates on the project.",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    updated_at="2026-04-02T00:00:00Z",
                ),
            ]
        )
        session.commit()

        payload = PersonGraphVisualizer.to_dict(PersonCardGraphBuilder(session).build("John"))

        assert payload["graph_overview"] == {
            "related_person_count": 0,
            "direct_relation_count": 0,
            "fallback_relation_count": 0,
            "top_related_person_keys": [],
        }
        assert payload["related_persons"] == []
    finally:
        session.close()


def test_person_card_graph_builder_aggregates_relation_provenance_per_related_person(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence one",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="jane evidence two",
                    source="test://ev-003",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John collaborates with Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="relation",
                    entity_key="user.relation.project_collab",
                    content="The user and Jane align on the same project plan.",
                    confidence=0.85,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-03T00:00:00Z",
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
                    created_at="2026-04-03T00:00:00Z",
                    updated_at="2026-04-03T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    relation_type="RELATED_TO",
                    confidence=0.9,
                    evidence_ids='["ev-002","ev-003"]',
                    inferred_by="llm",
                    created_at="2026-04-03T01:00:00Z",
                    updated_at="2026-04-03T01:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build("John")
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["graph_overview"] == {
            "related_person_count": 1,
            "direct_relation_count": 1,
            "fallback_relation_count": 1,
            "top_related_person_keys": ["person:jane"],
        }
        assert payload["related_persons"] == [
            {
                "person_key": "person:jane",
                "name": "Jane",
                "relation": "RELATED_TO",
                "confidence": 0.9,
                "claim_count": 2,
                "evidence_count": 2,
                "related_claim_ids": ["claim-002", "claim-003"],
                "relation_ids": ["rel-001", "rel-002"],
                "evidence_ids": ["ev-001", "ev-002", "ev-003"],
                "inferred_by": ["llm", "system"],
                "graph_distance": 1,
                "is_direct": True,
                "used_evidence_people_fallback": True,
                "provenance_evidence_count": 3,
                "relation_count": 2,
                "summary": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: true; 2 stored relation(s); "
                    "3 provenance evidence item(s); inferred_by: llm, system"
                ),
                "support_mode": "speculative",
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-003"],
                    relation_ids=["rel-002"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.9,
                ),
            }
        ]
        markdown = PersonGraphVisualizer.to_markdown(card)
        assert "claims: 2" in markdown
        assert "stored relations: 2" in markdown
        assert "provenance evidence: 3" in markdown
        assert "inferred_by: llm, system" in markdown
        assert "support_mode: speculative" in markdown
        assert "summary: nearest RELATED_TO relation at distance 1" in markdown
        assert "claim_ids: claim-002, claim-003" in markdown
    finally:
        session.close()


def test_person_card_graph_builder_prioritizes_relation_type_in_sorting(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                    "person:bob": ["Bob"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="bob evidence",
                    source="test://ev-003",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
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
                    created_at="2026-04-01T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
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
                    created_at="2026-04-03T00:00:00Z",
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
                    created_at="2026-04-03T00:00:00Z",
                    updated_at="2026-04-03T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    relation_type="CONTRADICTS",
                    confidence=0.82,
                    evidence_ids='["ev-001","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-03T01:00:00Z",
                    updated_at="2026-04-03T01:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        payload = PersonGraphVisualizer.to_dict(builder.build("John"))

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
                    "support_note": GRAPH_SUPPORT_NOTE,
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
        assert [item["relation"] for item in payload["related_persons"]] == [
            "CONTRADICTS",
            "RELATED_TO",
        ]
        markdown = PersonGraphVisualizer.to_markdown(builder.build("John"))
        assert "## 冲突聚焦" in markdown
        assert "Top Conflicting Persons: person:bob" in markdown
        assert "claims: 1" in markdown
        assert "nearest CONTRADICTS relation at distance 1" in markdown
        assert "claim_ids: claim-003" in markdown
    finally:
        session.close()


def test_person_card_graph_builder_prioritizes_non_fallback_relations_with_same_distance_and_type(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                    "person:bob": ["Bob"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="bob evidence one",
                    source="test://ev-003",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-004",
                    content="bob evidence two",
                    source="test://ev-004",
                    captured_at="2026-04-04T00:00:00Z",
                    ingested_at="2026-04-04T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John has two collaborators",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane works directly with John",
                    confidence=0.5,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="relation",
                    entity_key="user.relation.bob_project_one",
                    content="John and Bob share one project",
                    confidence=0.95,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-03T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-004",
                    claim_type="relation",
                    entity_key="user.relation.bob_project_two",
                    content="John and Bob share another project",
                    confidence=0.99,
                    evidence_ids='["ev-004"]',
                    state="active",
                    created_at="2026-04-04T00:00:00Z",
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
                    created_at="2026-04-05T00:00:00Z",
                    updated_at="2026-04-05T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-001",
                    target_claim_id="claim-003",
                    relation_type="RELATED_TO",
                    confidence=0.95,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at="2026-04-05T00:00:01Z",
                    updated_at="2026-04-05T00:00:01Z",
                ),
                ClaimRelationORM(
                    id="rel-003",
                    source_claim_id="claim-001",
                    target_claim_id="claim-004",
                    relation_type="RELATED_TO",
                    confidence=0.99,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at="2026-04-05T00:00:02Z",
                    updated_at="2026-04-05T00:00:02Z",
                ),
            ]
        )
        session.commit()

        payload = PersonGraphVisualizer.to_dict(PersonCardGraphBuilder(session).build("John"))

        assert payload["graph_overview"] == {
            "related_person_count": 2,
            "direct_relation_count": 2,
            "fallback_relation_count": 1,
            "top_related_person_keys": ["person:jane", "person:bob"],
        }
        assert payload["graph_stats"] == {
            "total_relations": 3,
            "implies": 0,
            "contradicts": 0,
            "related_to": 3,
        }
        assert [item["person_key"] for item in payload["related_persons"]] == [
            "person:jane",
            "person:bob",
        ]
        assert payload["related_persons"][0]["used_evidence_people_fallback"] is False
        assert payload["related_persons"][0]["provenance_evidence_count"] == 2
        assert payload["related_persons"][1]["used_evidence_people_fallback"] is True
        assert payload["related_persons"][1]["provenance_evidence_count"] == 0
        assert payload["related_persons"][1]["relation_count"] == 2
    finally:
        session.close()


def test_person_card_graph_builder_uses_nearest_relation_type_for_single_person(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="jane update evidence",
                    source="test://ev-003",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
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
                    created_at="2026-04-01T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane contradicts the previous plan",
                    confidence=0.7,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-03T00:00:00Z",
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
                    created_at="2026-04-03T00:00:00Z",
                    updated_at="2026-04-03T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-002",
                    target_claim_id="claim-003",
                    relation_type="CONTRADICTS",
                    confidence=0.95,
                    evidence_ids='["ev-002","ev-003"]',
                    inferred_by="llm",
                    created_at="2026-04-03T01:00:00Z",
                    updated_at="2026-04-03T01:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        payload = PersonGraphVisualizer.to_dict(builder.build("John", graph_depth=2))

        assert payload["graph_overview"] == {
            "related_person_count": 1,
            "direct_relation_count": 1,
            "fallback_relation_count": 0,
            "top_related_person_keys": ["person:jane"],
        }
        assert payload["graph_stats"] == {
            "total_relations": 2,
            "implies": 0,
            "contradicts": 1,
            "related_to": 1,
        }
        assert payload["related_persons"] == [
            {
                "person_key": "person:jane",
                "name": "Jane",
                "relation": "RELATED_TO",
                "confidence": 0.7,
                "claim_count": 2,
                "evidence_count": 2,
                "related_claim_ids": ["claim-002", "claim-003"],
                "relation_ids": ["rel-001", "rel-002"],
                "evidence_ids": ["ev-001", "ev-002"],
                "inferred_by": ["llm", "system"],
                "graph_distance": 1,
                "is_direct": True,
                "used_evidence_people_fallback": False,
                "provenance_evidence_count": 2,
                "relation_count": 2,
                "summary": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: false; 2 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: llm, system"
                ),
                "support_mode": "speculative",
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002"],
                    relation_ids=["rel-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.7,
                ),
            }
        ]
    finally:
        session.close()


def test_person_card_from_session_excludes_non_active_claims(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-active",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom likes tea",
                    confidence=0.95,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-flagged",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="Mom might dislike tea",
                    confidence=0.4,
                    evidence_ids='["ev-001"]',
                    state="flagged",
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=list(session.query(ClaimORM).all()),
        )
        card = service.build_person_card(name="mom")

        assert card.claim_count == 1
        assert [claim["id"] for claim in card.claims] == ["claim-active"]
    finally:
        session.close()


def test_person_card_graph_builder_skips_non_active_related_claims(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
            ]
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John likes Jane",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane works with John",
                    confidence=0.5,
                    evidence_ids='["ev-002"]',
                    state="flagged",
                    created_at="2026-04-02T00:00:00Z",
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
                    created_at="2026-04-02T00:00:00Z",
                    updated_at="2026-04-02T00:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build("John")
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["related_persons"] == []
        assert payload["graph_stats"] == {
            "total_relations": 0,
            "implies": 0,
            "contradicts": 0,
            "related_to": 0,
        }
        assert payload["conflict_spotlight"] == {
            "conflict_person_count": 0,
            "top_conflicting_person_keys": [],
            "top_conflicts": [],
        }
    finally:
        session.close()


def test_person_card_from_session_updates_access_and_auto_promotes(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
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
                created_at="2026-03-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
                access_count=4,
            )
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=list(session.query(ClaimORM).all()),
        )
        card = service.build_person_card(name="mom", track_access=True)

        assert card.claim_count == 1
        assert card.claims[0]["access_count"] == 5
        assert card.claims[0]["last_accessed_at"]
        assert card.claims[0]["memory_level"] == "long_term"
        last_accessed_at = datetime.fromisoformat(
            card.claims[0]["last_accessed_at"].replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        expected_days_since_created = (
            last_accessed_at - datetime(2026, 3, 1, tzinfo=timezone.utc)
        ).days
        assert card.claims[0]["auto_promotion"] == {
            "from_level": "working",
            "to_level": "long_term",
            "reason": "auto_promote_recall",
            "triggered_by": "recall",
            "decision_basis": {
                "matched_on": "access_count",
                "access_count": 5,
                "promote_after_accesses": 3,
                "days_since_created": expected_days_since_created,
                "promote_after_days": 3,
                "confidence": 0.95,
                "min_confidence_for_promote": 0.55,
            },
        }

        stored_claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        assert stored_claim.access_count == 5
        assert stored_claim.last_accessed_at is not None
        assert stored_claim.memory_level == "long_term"

        transitions = session.query(MemoryLevelTransitionORM).filter_by(claim_id="claim-001").all()
        assert len(transitions) == 1
        assert transitions[0].from_level == "working"
        assert transitions[0].to_level == "long_term"
        assert transitions[0].reason == "auto_promote_recall"
        assert (
            transitions[0].decision_basis_dict()
            == card.claims[0]["auto_promotion"]["decision_basis"]
        )
    finally:
        session.close()


def test_person_card_from_session_keeps_no_promotion_branch_clean(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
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
                created_at="2026-05-14T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
                access_count=1,
            )
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=list(session.query(ClaimORM).all()),
        )
        card = service.build_person_card(
            name="mom", track_access=True, now_iso="2026-05-14T00:00:00Z"
        )

        assert card.claim_count == 1
        assert card.claims[0]["access_count"] == 2
        assert card.claims[0]["last_accessed_at"]
        assert card.claims[0]["memory_level"] == "working"
        assert "auto_promotion" not in card.claims[0]

        stored_claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        assert stored_claim.access_count == 2
        assert stored_claim.last_accessed_at is not None
        assert stored_claim.memory_level == "working"

        transitions = session.query(MemoryLevelTransitionORM).filter_by(claim_id="claim-001").all()
        assert transitions == []
    finally:
        session.close()


def test_person_card_from_session_auto_promotes_on_age_days_path(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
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
                created_at="2026-03-01T00:00:00Z",
                metadata_json="{}",
                memory_level="working",
                access_count=1,
                last_accessed_at="2026-03-05T00:00:00Z",
            )
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=list(session.query(ClaimORM).all()),
        )
        card = service.build_person_card(name="mom", track_access=True)

        assert card.claim_count == 1
        assert card.claims[0]["access_count"] == 2
        assert card.claims[0]["memory_level"] == "long_term"
        assert card.claims[0]["auto_promotion"]["from_level"] == "working"
        assert card.claims[0]["auto_promotion"]["to_level"] == "long_term"
        assert card.claims[0]["auto_promotion"]["decision_basis"]["matched_on"] == "age_days"
        assert card.claims[0]["auto_promotion"]["decision_basis"]["days_since_created"] >= 30

        stored_claim = session.query(ClaimORM).filter_by(id="claim-001").one()
        assert stored_claim.memory_level == "long_term"

        transitions = session.query(MemoryLevelTransitionORM).filter_by(claim_id="claim-001").all()
        assert len(transitions) == 1
        assert transitions[0].from_level == "working"
        assert transitions[0].to_level == "long_term"
        assert transitions[0].reason == "auto_promote_recall"
        assert (
            transitions[0].decision_basis_dict()
            == card.claims[0]["auto_promotion"]["decision_basis"]
        )
    finally:
        session.close()


def test_person_card_from_session_respects_memory_level_filters(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                ClaimORM(
                    id="claim-working",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="working claim",
                    confidence=0.8,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-long-term",
                    claim_type="person_attribute",
                    entity_key="person:mother",
                    content="long term claim",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="long_term",
                ),
            ]
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=list(session.query(ClaimORM).all()),
        )
        card = service.build_person_card(
            name="mom",
            include_working=False,
            include_long_term=True,
        )

        assert card.claim_count == 1
        assert [claim["id"] for claim in card.claims] == ["claim-long-term"]
    finally:
        session.close()


def test_person_card_from_session_includes_session_context(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["妈妈", "mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="about mom",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:mother"]}',
                is_deleted=0,
            )
        )
        session.add(
            SessionMemoryORM(
                id="session-memory-001",
                session_id="sess-001",
                user_id="user:default",
                content="Mom asked to avoid morning calls",
                memory_type="context",
                created_at="2026-04-02T00:00:00Z",
                expires_at="2026-04-03T00:00:00Z",
            )
        )
        session.add(
            SessionMemoryORM(
                id="session-memory-002",
                session_id="sess-001",
                user_id="user:other",
                content="Other user context",
                memory_type="context",
                created_at="2026-04-02T01:00:00Z",
                expires_at="2026-04-03T01:00:00Z",
            )
        )
        session.commit()

        service = PersonCardService.from_session(
            session=session,
            evidence_rows=list(session.query(EvidenceORM).all()),
            claim_rows=[],
        )
        card = service.build_person_card(
            name="mom",
            include_session=True,
            session_id="sess-001",
            user_id="user:default",
            now_iso="2026-04-02T12:00:00Z",
        )

        assert card.session_memory_count == 1
        assert card.session_memories == [
            {
                "id": "session-memory-001",
                "session_id": "sess-001",
                "user_id": "user:default",
                "content": "Mom asked to avoid morning calls",
                "memory_type": "context",
                "created_at": "2026-04-02T00:00:00Z",
                "expires_at": "2026-04-03T00:00:00Z",
            }
        ]
    finally:
        session.close()


def test_person_card_graph_builder_includes_session_context(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:john": ["John"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="john evidence",
                source="test://ev-001",
                captured_at="2026-04-01T00:00:00Z",
                ingested_at="2026-04-01T00:00:00Z",
                type="text",
                metadata_json='{"people":["person:john"]}',
                is_deleted=0,
            )
        )
        session.add(
            SessionMemoryORM(
                id="session-memory-001",
                session_id="sess-graph",
                user_id="user:default",
                content="John is only available after lunch today",
                memory_type="state",
                created_at="2026-04-02T00:00:00Z",
                expires_at="2026-04-03T00:00:00Z",
            )
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build(
            "John",
            include_session=True,
            session_id="sess-graph",
            user_id="user:default",
            now_iso="2026-04-02T12:00:00Z",
        )
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["session_memory_count"] == 1
        assert (
            payload["session_memories"][0]["content"] == "John is only available after lunch today"
        )
        assert "Session Context" in PersonGraphVisualizer.to_markdown(card)
    finally:
        session.close()


def test_person_card_graph_builder_timeline_keeps_session_buckets_from_full_session_support(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:john": ["John"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add(
            EvidenceORM(
                id="ev-001",
                content="john evidence",
                source="test://ev-001",
                captured_at="2026-04-18T08:00:00Z",
                ingested_at="2026-04-18T08:00:00Z",
                type="text",
                metadata_json='{"people":["person:john"]}',
                is_deleted=0,
            )
        )
        session.add_all(
            [
                SessionMemoryORM(
                    id="session-memory-new",
                    session_id="sess-graph",
                    user_id="user:default",
                    content="Newest context",
                    memory_type="state",
                    created_at="2026-04-18T10:00:00Z",
                    expires_at="2099-04-19T00:00:00Z",
                ),
                SessionMemoryORM(
                    id="session-memory-old",
                    session_id="sess-graph",
                    user_id="user:default",
                    content="Older context",
                    memory_type="state",
                    created_at="2026-04-17T10:00:00Z",
                    expires_at="2099-04-19T00:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build(
            "John",
            include_session=True,
            session_id="sess-graph",
            user_id="user:default",
            limit_session_memories=1,
            include_timeline=True,
            timeline_bucket_limit=5,
        )
        payload = PersonGraphVisualizer.to_dict(card)

        assert payload["session_memory_count"] == 2
        assert [memory["id"] for memory in payload["session_memories"]] == ["session-memory-new"]
        assert payload["timeline_bucket_count"] == 2
        assert payload["timeline"][0]["bucket"] == "2026-04-18"
        assert payload["timeline"][0]["session_memory_ids"] == ["session-memory-new"]
        assert payload["timeline"][1]["bucket"] == "2026-04-17"
        assert payload["timeline"][1]["session_memory_count"] == 1
        assert payload["timeline"][1]["session_memory_ids"] == ["session-memory-old"]
    finally:
        session.close()


def test_person_card_graph_builder_respects_graph_depth(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps(
                {
                    "person:john": ["John"],
                    "person:jane": ["Jane"],
                    "person:bob": ["Bob"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="john evidence",
                    source="test://ev-001",
                    captured_at="2026-04-01T00:00:00Z",
                    ingested_at="2026-04-01T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:john"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-002",
                    content="jane evidence",
                    source="test://ev-002",
                    captured_at="2026-04-02T00:00:00Z",
                    ingested_at="2026-04-02T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:jane"]}',
                    is_deleted=0,
                ),
                EvidenceORM(
                    id="ev-003",
                    content="bob evidence",
                    source="test://ev-003",
                    captured_at="2026-04-03T00:00:00Z",
                    ingested_at="2026-04-03T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:bob"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="person_attribute",
                    entity_key="person:john",
                    content="John works with Jane",
                    confidence=0.8,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-002",
                    claim_type="person_attribute",
                    entity_key="person:jane",
                    content="Jane collaborates with Bob",
                    confidence=0.8,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-02T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
                ClaimORM(
                    id="claim-003",
                    claim_type="person_attribute",
                    entity_key="person:bob",
                    content="Bob handles operations",
                    confidence=0.8,
                    evidence_ids='["ev-003"]',
                    state="active",
                    created_at="2026-04-03T00:00:00Z",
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
                    created_at="2026-04-03T00:00:00Z",
                    updated_at="2026-04-03T00:00:00Z",
                ),
                ClaimRelationORM(
                    id="rel-002",
                    source_claim_id="claim-002",
                    target_claim_id="claim-003",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids='["ev-002","ev-003"]',
                    inferred_by="system",
                    created_at="2026-04-03T01:00:00Z",
                    updated_at="2026-04-03T01:00:00Z",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)

        shallow_card = builder.build("John", graph_depth=1)
        shallow_payload = PersonGraphVisualizer.to_dict(shallow_card)
        assert shallow_payload["graph_overview"] == {
            "related_person_count": 1,
            "direct_relation_count": 1,
            "fallback_relation_count": 0,
            "top_related_person_keys": ["person:jane"],
        }
        assert shallow_payload["related_persons"] == [
            {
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
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002"],
                    relation_ids=["rel-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.7,
                ),
            }
        ]

        deep_card = builder.build("John", graph_depth=2)
        deep_payload = PersonGraphVisualizer.to_dict(deep_card)
        assert deep_payload["graph_overview"] == {
            "related_person_count": 2,
            "direct_relation_count": 1,
            "fallback_relation_count": 0,
            "top_related_person_keys": ["person:jane", "person:bob"],
        }
        assert deep_payload["related_persons"] == [
            {
                "person_key": "person:jane",
                "name": "Jane",
                "relation": "RELATED_TO",
                "confidence": 0.7,
                "claim_count": 1,
                "evidence_count": 1,
                "related_claim_ids": ["claim-002"],
                "relation_ids": ["rel-001", "rel-002"],
                "evidence_ids": ["ev-001", "ev-002"],
                "inferred_by": ["system"],
                "graph_distance": 1,
                "is_direct": True,
                "used_evidence_people_fallback": False,
                "provenance_evidence_count": 2,
                "relation_count": 2,
                "summary": (
                    "nearest RELATED_TO relation at distance 1; direct: true; "
                    "evidence_people_fallback: false; 2 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "support_mode": "speculative",
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002"],
                    relation_ids=["rel-001"],
                    relation_types=["RELATED_TO"],
                    path_confidence=0.7,
                ),
            },
            {
                "person_key": "person:bob",
                "name": "Bob",
                "relation": "RELATED_TO",
                "confidence": 0.7,
                "claim_count": 1,
                "evidence_count": 1,
                "related_claim_ids": ["claim-003"],
                "relation_ids": ["rel-002"],
                "evidence_ids": ["ev-002", "ev-003"],
                "inferred_by": ["system"],
                "graph_distance": 2,
                "is_direct": False,
                "used_evidence_people_fallback": False,
                "provenance_evidence_count": 2,
                "relation_count": 1,
                "summary": (
                    "nearest RELATED_TO relation at distance 2; direct: false; "
                    "evidence_people_fallback: false; 1 stored relation(s); "
                    "2 provenance evidence item(s); inferred_by: system"
                ),
                "support_mode": "speculative",
                "support_note": GRAPH_SUPPORT_NOTE,
                "representative_path": _representative_path(
                    node_path=["claim-001", "claim-002", "claim-003"],
                    relation_ids=["rel-001", "rel-002"],
                    relation_types=["RELATED_TO", "RELATED_TO"],
                    path_confidence=0.7,
                ),
            },
        ]
    finally:
        session.close()


def test_person_card_graph_builder_surfaces_category_suggestions(tmp_path) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["Mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

        session.add_all(
            [
                EvidenceORM(
                    id="ev-001",
                    content="Mom works on OpenEternal",
                    source="test://ev-001",
                    captured_at="2026-04-18T00:00:00Z",
                    ingested_at="2026-04-18T00:00:00Z",
                    type="text",
                    metadata_json='{"people":["person:mother"]}',
                    is_deleted=0,
                ),
                ClaimORM(
                    id="claim-001",
                    claim_type="project",
                    entity_key="user.project.openeternal",
                    content="Mom is active in OpenEternal",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-04-18T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                ),
            ]
        )
        session.commit()

        builder = PersonCardGraphBuilder(session)
        card = builder.build("Mom", include_category_suggestions=True)
        payload = PersonGraphVisualizer.to_dict(card)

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
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            }
        ]

        markdown = PersonGraphVisualizer.to_markdown(card)
        assert "## Category Suggestions" in markdown
        assert "openeternal [project]" in markdown
    finally:
        session.close()


def test_person_card_graph_builder_category_suggestions_keep_support_from_full_active_claims(
    tmp_path,
) -> None:
    session = _make_session()
    try:
        alias_path = tmp_path / "aliases.json"
        alias_path.write_text(
            json.dumps({"person:mother": ["Mom"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        IdentityStore(session).import_aliases(path=alias_path)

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
                    id="claim-project",
                    claim_type="project",
                    entity_key="user.project.openeternal",
                    content="Mom is active in OpenEternal",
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

        reranker = MagicMock()
        reranker.rerank.side_effect = lambda *, query, candidates: candidates

        with patch(
            "openeternal.core.recall.person_card.RuleBasedReranker.from_env",
            return_value=reranker,
        ):
            builder = PersonCardGraphBuilder(session)
            card = builder.build("Mom", include_category_suggestions=True, limit_claims=1)
        payload = PersonGraphVisualizer.to_dict(card)

        assert [claim["id"] for claim in card.claims] == ["claim-visible"]
        assert payload["claims_count"] == 1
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
                    "manual category decision; tag evidence remains for people "
                    "correction only."
                ),
                "support_claim_count": 1,
                "support_evidence_count": 1,
            }
        ]
    finally:
        session.close()
