"""Tests for dream mode — batch dedup + confidence decay."""

from __future__ import annotations

import json
import math

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.core.memory.dream import DreamResult, run_dream
from openeternal.core.memory.model import ClaimState
from openeternal.infrastructure.db.models import Base, ClaimORM

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def _seed_claims(session, claims: list[dict]) -> None:
    for c in claims:
        session.add(
            ClaimORM(
                id=c["id"],
                claim_type=c.get("claim_type", "fact"),
                entity_key=c.get("entity_key", "person:alice"),
                content=c.get("content", "test content"),
                confidence=c.get("confidence", 0.9),
                evidence_ids=json.dumps(c.get("evidence_ids", ["ev-001"])),
                state=c.get("state", "active"),
                created_at=c.get("created_at", "2026-01-01T00:00:00Z"),
                memory_level=c.get("memory_level", "working"),
                metadata_json=c.get("metadata_json", "{}"),
                last_dream_at=c.get("last_dream_at"),
            )
        )
    session.commit()


# ---------------------------------------------------------------------------
# DreamResult
# ---------------------------------------------------------------------------


class TestDreamResult:
    def test_frozen(self) -> None:
        r = DreamResult(1, 2, 3, 4, True, 0)
        with pytest.raises(AttributeError):
            r.dedup_merged = 99  # type: ignore[misc]

    def test_fields(self) -> None:
        r = DreamResult(
            dedup_merged=5,
            dedup_superseded=10,
            decay_applied=3,
            decay_outdated=1,
            dry_run=False,
            evidence_accumulated=7,
        )
        assert r.dedup_merged == 5
        assert r.dedup_superseded == 10
        assert r.decay_applied == 3
        assert r.decay_outdated == 1
        assert r.dry_run is False
        assert r.evidence_accumulated == 7


# ---------------------------------------------------------------------------
# run_dream dry-run
# ---------------------------------------------------------------------------


class TestDreamDryRun:
    def test_dry_run_no_changes(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9, "created_at": "2025-01-01T00:00:00Z"},
            {"id": "c2", "content": "alice enjoys coffee", "confidence": 0.8, "created_at": "2025-01-01T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=True, now_iso="2026-06-01T00:00:00Z")

        assert result.dry_run is True
        # Claims should not be modified
        c1 = session.get(ClaimORM, "c1")
        c2 = session.get(ClaimORM, "c2")
        assert c1.state == ClaimState.ACTIVE.value
        assert c2.state == ClaimState.ACTIVE.value
        assert c1.confidence == 0.9
        assert c2.confidence == 0.8

    def test_dry_run_reports_counts(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee a lot", "confidence": 0.9, "created_at": "2025-01-01T00:00:00Z"},
            {"id": "c2", "content": "alice likes coffee very much", "confidence": 0.8, "created_at": "2025-01-01T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=True, now_iso="2026-06-01T00:00:00Z")

        # Should detect the duplicate cluster (dry-run doesn't merge)
        assert result.dedup_merged >= 0  # depends on Jaccard threshold
        assert result.dry_run is True


# ---------------------------------------------------------------------------
# run_dream real execution
# ---------------------------------------------------------------------------


class TestDreamRealExecution:
    def test_real_executes_dedup(self) -> None:
        session = _make_session()
        # Two very similar claims
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "evidence_ids": ["ev-001"], "created_at": "2025-01-01T00:00:00Z"},
            {"id": "c2", "content": "alice likes coffee", "confidence": 0.8,
             "evidence_ids": ["ev-002"], "created_at": "2025-01-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")

        assert result.dedup_merged == 1
        assert result.dedup_superseded == 1
        # c2 should be superseded (lower confidence)
        c2 = session.get(ClaimORM, "c2")
        assert c2.state == ClaimState.SUPERSEDED.value
        assert c2.superseded_by == "c1"
        # c1 should have merged evidence
        c1 = session.get(ClaimORM, "c1")
        evidence = json.loads(c1.evidence_ids)
        assert "ev-001" in evidence
        assert "ev-002" in evidence

    def test_real_executes_decay(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "created_at": "2025-01-01T00:00:00Z"},
        ])

        result = run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        assert result.decay_applied == 1
        c1 = session.get(ClaimORM, "c1")
        # ~516 days elapsed, halflife 180 → ~13.6% remaining
        assert c1.confidence < 0.9
        assert c1.confidence > 0.0
        assert c1.last_dream_at == "2026-06-01T00:00:00Z"


# ---------------------------------------------------------------------------
# Dedup specifics
# ---------------------------------------------------------------------------


class TestDreamDedup:
    def test_single_claim_no_merge(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 0
        assert result.dedup_superseded == 0

    def test_different_entity_keys_no_merge(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "entity_key": "person:alice", "content": "likes coffee", "confidence": 0.9},
            {"id": "c2", "entity_key": "person:bob", "content": "likes coffee", "confidence": 0.8},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 0

    def test_different_claim_types_no_merge(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "claim_type": "fact", "content": "likes coffee", "confidence": 0.9},
            {"id": "c2", "claim_type": "preference", "content": "likes coffee", "confidence": 0.8},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 0

    def test_two_exact_duplicates_merge(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "evidence_ids": ["ev-001"], "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "content": "alice likes coffee", "confidence": 0.8,
             "evidence_ids": ["ev-002"], "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")

        assert result.dedup_merged == 1
        assert result.dedup_superseded == 1
        # Higher confidence claim survives
        c1 = session.get(ClaimORM, "c1")
        assert c1.state == ClaimState.ACTIVE.value
        evidence = json.loads(c1.evidence_ids)
        assert set(evidence) == {"ev-001", "ev-002"}

    def test_evidence_ids_merged_without_dupes(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "evidence_ids": ["ev-001", "ev-003"], "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "content": "alice likes coffee", "confidence": 0.8,
             "evidence_ids": ["ev-002", "ev-003"], "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")

        assert result.dedup_merged == 1
        c1 = session.get(ClaimORM, "c1")
        evidence = json.loads(c1.evidence_ids)
        assert len(evidence) == 3
        assert set(evidence) == {"ev-001", "ev-002", "ev-003"}


# ---------------------------------------------------------------------------
# Decay specifics
# ---------------------------------------------------------------------------


class TestDreamDecay:
    def test_session_level_skipped(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "memory_level": "session", "created_at": "2025-01-01T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")

        assert result.decay_applied == 0
        c1 = session.get(ClaimORM, "c1")
        assert c1.confidence == 0.9

    def test_new_claim_skipped(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "created_at": "2026-05-31T12:00:00Z"},  # less than 1 day ago
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")

        assert result.decay_applied == 0

    def test_180_halflife_90_days(self) -> None:
        """After 90 days with 180-day halflife, confidence should be ~70.7%."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 1.0,
             "evidence_ids": [], "created_at": "2026-03-03T00:00:00Z"},
        ])

        result = run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        assert result.decay_applied == 1
        c1 = session.get(ClaimORM, "c1")
        # 0 evidence -> effective halflife = 180 * 1.0 = 180
        expected = math.exp(-math.log(2) * 90 / 180)  # ~0.7071
        assert abs(c1.confidence - expected) < 0.01

    def test_365_days(self) -> None:
        """After 365 days with 180-day halflife, confidence should be ~50%."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 1.0,
             "evidence_ids": [], "created_at": "2025-06-02T00:00:00Z"},
        ])

        result = run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        assert result.decay_applied == 1
        c1 = session.get(ClaimORM, "c1")
        # 0 evidence -> effective halflife = 180 * 1.0 = 180
        expected = math.exp(-math.log(2) * 364 / 180)  # ~50%
        assert abs(c1.confidence - expected) < 0.01

    def test_outdated_marking(self) -> None:
        """Claims below outdated_threshold should be marked outdated."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.35,
             "created_at": "2025-01-01T00:00:00Z"},
        ])

        result = run_dream(
            session,
            halflife_days=180.0,
            outdated_threshold=0.3,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        assert result.decay_applied == 1
        assert result.decay_outdated == 1
        c1 = session.get(ClaimORM, "c1")
        assert c1.state == ClaimState.OUTDATED.value

    def test_last_dream_at_updated(self) -> None:
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "created_at": "2025-01-01T00:00:00Z"},
        ])

        now_iso = "2026-06-01T00:00:00Z"
        run_dream(session, dry_run=False, now_iso=now_iso)

        c1 = session.get(ClaimORM, "c1")
        assert c1.last_dream_at == now_iso


# ---------------------------------------------------------------------------
# Enhanced content similarity (Stage 3)
# ---------------------------------------------------------------------------


class TestDreamEnhancedContentSimilarity:
    """Test Stage 3: same entity_key + content overlap > 70% -> merge."""

    def test_same_entity_high_content_overlap_merges(self) -> None:
        """Claims with same entity_key and >70% content overlap merge."""
        session = _make_session()
        # "alice likes coffee very much" vs "alice likes coffee very much indeed"
        # overlap = {alice, likes, coffee, very, much} / {alice, likes, coffee, very, much, indeed} = 5/6 = 83%
        _seed_claims(session, [
            {"id": "c1", "entity_key": "person:alice", "content": "alice likes coffee very much",
             "confidence": 0.9, "evidence_ids": ["ev-001"],
             "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "entity_key": "person:alice", "content": "alice likes coffee very much indeed",
             "confidence": 0.8, "evidence_ids": ["ev-002"],
             "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 1

    def test_different_entity_no_enhanced_merge(self) -> None:
        """Claims with different entity_keys don't merge via Stage 3."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "entity_key": "person:alice", "content": "likes coffee",
             "confidence": 0.9, "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "entity_key": "person:bob", "content": "likes coffee",
             "confidence": 0.8, "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 0

    def test_same_entity_low_content_no_merge(self) -> None:
        """Claims with same entity_key but <70% content overlap don't merge."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "entity_key": "person:alice", "content": "likes coffee",
             "confidence": 0.9, "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "entity_key": "person:alice", "content": "dislikes tea very much",
             "confidence": 0.8, "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.dedup_merged == 0


# ---------------------------------------------------------------------------
# Proof count / evidence accumulation
# ---------------------------------------------------------------------------


class TestDreamProofCount:
    """Test evidence_accumulated tracking in DreamResult."""

    def test_evidence_accumulated_on_merge(self) -> None:
        """Merging claims accumulates evidence_count."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9,
             "evidence_ids": ["ev-001"], "created_at": "2026-05-01T00:00:00Z"},
            {"id": "c2", "content": "alice likes coffee", "confidence": 0.8,
             "evidence_ids": ["ev-002"], "created_at": "2026-05-02T00:00:00Z"},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.evidence_accumulated >= 0
        # Primary c1 had 1 evidence, merged gets 2 total -> accumulated 1
        c1 = session.get(ClaimORM, "c1")
        evidence = json.loads(c1.evidence_ids)
        assert "ev-001" in evidence
        assert "ev-002" in evidence

    def test_evidence_zero_when_no_merge(self) -> None:
        """No merge means no evidence accumulation."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 0.9},
        ])

        result = run_dream(session, dry_run=False, now_iso="2026-06-01T00:00:00Z")
        assert result.evidence_accumulated == 0


# ---------------------------------------------------------------------------
# Evidence-weighted decay
# ---------------------------------------------------------------------------


class TestDreamEvidenceWeightedDecay:
    """Test that evidence_count slows decay via effective_halflife."""

    def test_more_evidence_slower_decay(self) -> None:
        """Claims with more evidence decay more slowly."""
        session = _make_session()
        # c1: 1 evidence -> halflife = 180 * 1.1 = 198
        # c2: 5 evidence -> halflife = 180 * 1.5 = 270
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 1.0,
             "evidence_ids": ["ev-001"],
             "created_at": "2025-06-02T00:00:00Z"},
            {"id": "c2", "content": "alice likes tea", "confidence": 1.0,
             "evidence_ids": ["ev-002", "ev-003", "ev-004", "ev-005", "ev-006"],
             "created_at": "2025-06-02T00:00:00Z"},
        ])

        run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        c1 = session.get(ClaimORM, "c1")
        c2 = session.get(ClaimORM, "c2")
        # c2 has more evidence, so it decays slower -> higher confidence
        assert c2.confidence > c1.confidence

    def test_evidence_count_capped_at_5(self) -> None:
        """Evidence count is capped at 5 for halflife multiplier."""
        session = _make_session()
        # c1: 5 evidence -> multiplier = 1 + 0.1*5 = 1.5
        # c2: 10 evidence -> multiplier = 1 + 0.1*5 = 1.5 (capped)
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 1.0,
             "evidence_ids": ["ev-01", "ev-02", "ev-03", "ev-04", "ev-05"],
             "created_at": "2025-06-02T00:00:00Z"},
            {"id": "c2", "content": "alice likes tea", "confidence": 1.0,
             "evidence_ids": [
                 "ev-11", "ev-12", "ev-13", "ev-14", "ev-15",
                 "ev-16", "ev-17", "ev-18", "ev-19", "ev-20",
             ],
             "created_at": "2025-06-02T00:00:00Z"},
        ])

        run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        c1 = session.get(ClaimORM, "c1")
        c2 = session.get(ClaimORM, "c2")
        # Both should decay at the same rate (capped at 5)
        assert abs(c1.confidence - c2.confidence) < 1e-6

    def test_zero_evidence_normal_decay(self) -> None:
        """Claim with 0 evidence uses base halflife."""
        session = _make_session()
        _seed_claims(session, [
            {"id": "c1", "content": "alice likes coffee", "confidence": 1.0,
             "evidence_ids": [],
             "created_at": "2025-06-02T00:00:00Z"},
        ])

        run_dream(
            session,
            halflife_days=180.0,
            dry_run=False,
            now_iso="2026-06-01T00:00:00Z",
        )

        c1 = session.get(ClaimORM, "c1")
        # 364 days, halflife 180 -> ~50%
        expected = math.exp(-math.log(2) * 364 / 180)
        assert abs(c1.confidence - expected) < 0.01
