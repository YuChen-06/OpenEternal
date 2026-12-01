"""Tests for openeternal.core.extraction.pipeline — extraction domain logic."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from openeternal.core.evidence.model import Evidence
from openeternal.core.extraction.pipeline import (
    ExtractionParams,
    ExtractionResult,
    build_extractor,
    process_claim_through_gate,
    resolve_person_key,
    to_domain_evidences,
)
from openeternal.core.memory.model import Claim
from openeternal.infrastructure.db.models import Base, ConversationORM


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


def _make_claim(**overrides) -> Claim:
    defaults = dict(
        id="claim-001",
        claim_type="preference",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids=("ev-001",),
        state="active",
        created_at="2026-04-02T00:00:00Z",
    )
    defaults.update(overrides)
    return Claim(**defaults)


def _mock_gate_result(decision: str):
    """Create a GateResult-like object with the given decision."""
    result = MagicMock()
    result.decision = decision
    result.reasons = []
    return result


@dataclass
class _FakeRawEvidence:
    """Minimal stand-in for an ORM evidence row."""
    id: str
    content: str
    source: str
    captured_at: str
    ingested_at: str
    type: str
    _metadata_json: str
    is_deleted: bool = False
    deleted_at: str | None = None

    def metadata_dict(self) -> dict:
        import json
        try:
            return json.loads(self._metadata_json)
        except Exception:
            return {}


def _raw_evidence(evidence_id: str = "ev-001", content: str = "Alice likes coffee", **kw) -> _FakeRawEvidence:
    # Map caller-friendly 'metadata_json' to internal '_metadata_json'
    if "metadata_json" in kw:
        kw["_metadata_json"] = kw.pop("metadata_json")
    defaults = dict(
        id=evidence_id,
        content=content,
        source=f"test://{evidence_id}",
        captured_at="2026-04-02T00:00:00Z",
        ingested_at="2026-04-02T00:00:01Z",
        type="text",
        _metadata_json="{}",
    )
    defaults.update(kw)
    return _FakeRawEvidence(**defaults)


# ---------------------------------------------------------------------------
# resolve_person_key
# ---------------------------------------------------------------------------


class TestResolvePersonKey:
    def test_explicit_key_returns_it_directly(self, db_session: Session) -> None:
        result = resolve_person_key(db_session, "person:alice", None)
        assert result == "person:alice"

    def test_explicit_key_ignores_conversation_id(self, db_session: Session) -> None:
        result = resolve_person_key(db_session, "person:alice", "conv-999")
        assert result == "person:alice"

    def test_from_conversation_with_person_key(self, db_session: Session) -> None:
        conv = ConversationORM(
            id="conv-001",
            title="test",
            person_key="person:bob",
            memory_mode="manual",
            created_at="2026-04-02T00:00:00Z",
            updated_at="2026-04-02T00:00:00Z",
        )
        db_session.add(conv)
        db_session.commit()

        result = resolve_person_key(db_session, None, "conv-001")
        assert result == "person:bob"

    def test_from_conversation_without_person_key(self, db_session: Session) -> None:
        conv = ConversationORM(
            id="conv-002",
            title="test",
            person_key=None,
            memory_mode="manual",
            created_at="2026-04-02T00:00:00Z",
            updated_at="2026-04-02T00:00:00Z",
        )
        db_session.add(conv)
        db_session.commit()

        result = resolve_person_key(db_session, None, "conv-002")
        assert result is None

    def test_nonexistent_conversation_returns_none(self, db_session: Session) -> None:
        result = resolve_person_key(db_session, None, "conv-nonexistent")
        assert result is None

    def test_both_none_returns_none(self, db_session: Session) -> None:
        result = resolve_person_key(db_session, None, None)
        assert result is None


# ---------------------------------------------------------------------------
# to_domain_evidences
# ---------------------------------------------------------------------------


class TestToDomainEvidences:
    def test_basic_conversion(self) -> None:
        raw = [_raw_evidence("ev-001", "Alice likes coffee")]
        result = to_domain_evidences(raw, pre_extract_entities=False)

        assert len(result) == 1
        ev = result[0]
        assert isinstance(ev, Evidence)
        assert ev.id == "ev-001"
        assert ev.content == "Alice likes coffee"
        assert ev.source == "test://ev-001"
        assert ev.type == "text"
        assert ev.metadata_json == {}

    def test_empty_list(self) -> None:
        result = to_domain_evidences([], pre_extract_entities=False)
        assert result == []

    def test_preserves_existing_metadata(self) -> None:
        import json
        raw = [_raw_evidence(
            "ev-001",
            metadata_json=json.dumps({"chat_name": "work", "is_self": True}),
        )]
        result = to_domain_evidences(raw, pre_extract_entities=False)

        assert result[0].metadata_json == {"chat_name": "work", "is_self": True}

    def test_entity_enrichment_adds_people(self) -> None:
        raw = [_raw_evidence(
            "ev-001",
            content="Meeting with [[person:alice]] about the project. @person:bob also joined.",
        )]
        result = to_domain_evidences(raw, pre_extract_entities=True)

        meta = result[0].metadata_json
        assert "person:alice" in meta.get("people", [])
        assert "person:bob" in meta.get("people", [])

    def test_entity_enrichment_preserves_original_metadata(self) -> None:
        import json
        raw = [_raw_evidence(
            "ev-001",
            content="Meeting with [[person:alice]]",
            metadata_json=json.dumps({"chat_name": "work"}),
        )]
        result = to_domain_evidences(raw, pre_extract_entities=True)

        meta = result[0].metadata_json
        assert meta["chat_name"] == "work"
        assert "person:alice" in meta.get("people", [])

    def test_entity_enrichment_no_entities_detected(self) -> None:
        raw = [_raw_evidence("ev-001", content="Just a plain sentence.")]
        result = to_domain_evidences(raw, pre_extract_entities=True)

        # No people/topics detected, metadata should be unchanged (empty dict)
        assert result[0].metadata_json == {}

    def test_multiple_evidences(self) -> None:
        raw = [
            _raw_evidence("ev-001", "First evidence"),
            _raw_evidence("ev-002", "Second evidence"),
            _raw_evidence("ev-003", "Third evidence"),
        ]
        result = to_domain_evidences(raw, pre_extract_entities=False)

        assert len(result) == 3
        assert [e.id for e in result] == ["ev-001", "ev-002", "ev-003"]

    def test_deleted_flag_preserved(self) -> None:
        raw = [_raw_evidence("ev-001", is_deleted=True, deleted_at="2026-04-02T01:00:00Z")]
        result = to_domain_evidences(raw, pre_extract_entities=False)

        assert result[0].is_deleted is True
        assert result[0].deleted_at == "2026-04-02T01:00:00Z"


# ---------------------------------------------------------------------------
# process_claim_through_gate
# ---------------------------------------------------------------------------


class TestProcessClaimThroughGate:
    def test_blocked_when_gate_blocks(self) -> None:
        claim_store = MagicMock()
        safety_gate = MagicMock()
        safety_gate.check_claim.return_value = _mock_gate_result("BLOCK")

        claim = _make_claim()
        result_claim, disposition = process_claim_through_gate(
            claim_store=claim_store, safety_gate=safety_gate, claim=claim, evidences=[],
        )

        assert disposition == "blocked"
        claim_store.find_exact_active_duplicate.assert_not_called()

    def test_merged_when_duplicate_found(self) -> None:
        existing = MagicMock()
        claim_store = MagicMock()
        claim_store.find_exact_active_duplicate.return_value = existing

        safety_gate = MagicMock()
        safety_gate.check_claim.return_value = _mock_gate_result("PASS")

        claim = _make_claim()
        result_claim, disposition = process_claim_through_gate(
            claim_store=claim_store, safety_gate=safety_gate, claim=claim, evidences=[],
        )

        assert disposition == "merged"
        claim_store.merge_reinforce.assert_called_once_with(existing, claim)

    def test_inserted_when_no_duplicate(self) -> None:
        claim_store = MagicMock()
        claim_store.find_exact_active_duplicate.return_value = None

        safety_gate = MagicMock()
        safety_gate.check_claim.return_value = _mock_gate_result("PASS")

        claim = _make_claim()
        result_claim, disposition = process_claim_through_gate(
            claim_store=claim_store, safety_gate=safety_gate, claim=claim, evidences=[],
        )

        assert disposition == "inserted"
        claim_store.merge_reinforce.assert_not_called()

    def test_flagged_claim_gets_flagged_state(self) -> None:
        claim_store = MagicMock()
        claim_store.find_exact_active_duplicate.return_value = None

        safety_gate = MagicMock()
        safety_gate.check_claim.return_value = _mock_gate_result("FLAG")

        claim = _make_claim()
        result_claim, disposition = process_claim_through_gate(
            claim_store=claim_store, safety_gate=safety_gate, claim=claim, evidences=[],
        )

        assert disposition == "inserted"
        assert result_claim.state == "flagged"

    def test_blocked_before_duplicate_check(self) -> None:
        """BLOCK disposition short-circuits: no duplicate check performed."""
        claim_store = MagicMock()
        safety_gate = MagicMock()
        safety_gate.check_claim.return_value = _mock_gate_result("BLOCK")

        claim = _make_claim()
        process_claim_through_gate(
            claim_store=claim_store, safety_gate=safety_gate, claim=claim, evidences=[],
        )

        claim_store.find_exact_active_duplicate.assert_not_called()
        claim_store.merge_reinforce.assert_not_called()


# ---------------------------------------------------------------------------
# build_extractor
# ---------------------------------------------------------------------------


class TestBuildExtractor:
    def test_default_params(self) -> None:
        from openeternal.core.memory.extractor import MemoryExtractor

        gw = MagicMock()
        extractor = build_extractor(gw)

        assert isinstance(extractor, MemoryExtractor)
        assert extractor._gateway is gw
        assert extractor._min_confidence == 0.6
        assert extractor._prompt_profile == "current"
        assert extractor._scorer is None
        assert extractor._use_system_prompt is True

    def test_custom_confidence_threshold(self) -> None:
        gw = MagicMock()
        extractor = build_extractor(gw, confidence_threshold=0.85)

        assert extractor._min_confidence == 0.85

    def test_custom_prompt_profile(self) -> None:
        gw = MagicMock()
        extractor = build_extractor(gw, prompt_profile="person_targeted")

        assert extractor._prompt_profile == "person_targeted"

    def test_no_system_prompt(self) -> None:
        gw = MagicMock()
        extractor = build_extractor(gw, no_system_prompt=True)

        assert extractor._use_system_prompt is False

    def test_min_score_creates_scorer(self) -> None:
        from openeternal.core.evidence.scorer import EvidenceScorer

        gw = MagicMock()
        extractor = build_extractor(gw, min_score=0.5)

        assert isinstance(extractor._scorer, EvidenceScorer)

    def test_zero_min_score_no_scorer(self) -> None:
        gw = MagicMock()
        extractor = build_extractor(gw, min_score=0.0)

        assert extractor._scorer is None

    def test_all_overrides(self) -> None:
        from openeternal.core.evidence.scorer import EvidenceScorer

        gw = MagicMock()
        extractor = build_extractor(
            gw,
            prompt_profile="person_targeted",
            confidence_threshold=0.75,
            no_system_prompt=True,
            min_score=0.3,
        )

        assert extractor._prompt_profile == "person_targeted"
        assert extractor._min_confidence == 0.75
        assert extractor._use_system_prompt is False
        assert isinstance(extractor._scorer, EvidenceScorer)


# ---------------------------------------------------------------------------
# ExtractionParams dataclass
# ---------------------------------------------------------------------------


class TestExtractionParams:
    def test_defaults(self) -> None:
        params = ExtractionParams()
        assert params.limit > 0
        assert params.source_type is None
        assert params.self_only is False
        assert params.since is None
        assert params.until is None
        assert params.person_key is None
        assert params.conversation_id is None
        assert params.min_score == 0.0
        assert params.min_confidence >= 0.0
        assert params.skip_claimed_evidence is True
        assert params.fuzzy_dedup is False
        assert params.prompt_profile == "current"
        assert params.no_system_prompt is False
        assert params.context_window == 0
        assert params.auto_group_by_person is False
        assert params.pre_extract_entities is False
        assert params.resolve_conflicts is False
        assert params.min_content_length is None

    def test_frozen(self) -> None:
        params = ExtractionParams()
        with pytest.raises(AttributeError):
            params.limit = 999  # type: ignore[misc]

    def test_custom_values(self) -> None:
        params = ExtractionParams(
            limit=50,
            source_type="chat_text",
            self_only=True,
            person_key="person:bob",
            min_confidence=0.8,
            prompt_profile="person_targeted",
        )
        assert params.limit == 50
        assert params.source_type == "chat_text"
        assert params.self_only is True
        assert params.person_key == "person:bob"
        assert params.min_confidence == 0.8
        assert params.prompt_profile == "person_targeted"


# ---------------------------------------------------------------------------
# ExtractionResult dataclass
# ---------------------------------------------------------------------------


class TestExtractionResult:
    def test_defaults(self) -> None:
        result = ExtractionResult(success=True)
        assert result.success is True
        assert result.evidence_processed == 0
        assert result.claims_extracted == 0
        assert result.claims_merged == 0
        assert result.claims_blocked == 0
        assert result.claims_flagged == 0
        assert result.llm_failures == 0
        assert result.duration_seconds == 0.0
        assert result.error is None

    def test_with_counts(self) -> None:
        result = ExtractionResult(
            success=True,
            evidence_processed=10,
            claims_extracted=5,
            claims_merged=2,
            claims_blocked=1,
            claims_flagged=0,
            llm_failures=1,
            duration_seconds=3.5,
        )
        assert result.evidence_processed == 10
        assert result.claims_extracted == 5
        assert result.claims_merged == 2
        assert result.duration_seconds == 3.5
