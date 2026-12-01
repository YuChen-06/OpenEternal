"""Tests for infrastructure/db/models.py — ORM helper methods (JSON parsing)."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.infrastructure.db.models import (
    Base,
    ClaimORM,
    EvidenceORM,
    MemoryLevelTransitionORM,
)


def _make_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


class TestEvidenceORMMetadataDict:
    def test_valid_json(self):
        session = _make_session()
        obj = EvidenceORM(
            id="ev-1",
            content="test",
            source="src-1",
            captured_at="2026-01-01T00:00:00Z",
            type="text",
            metadata_json='{"people": ["p1"], "tags": ["t1"]}',
        )
        session.add(obj)
        session.commit()
        result = session.get(EvidenceORM, "ev-1").metadata_dict()
        assert result == {"people": ["p1"], "tags": ["t1"]}

    def test_empty_string(self):
        session = _make_session()
        obj = EvidenceORM(
            id="ev-2",
            content="test",
            source="src-2",
            captured_at="2026-01-01T00:00:00Z",
            type="text",
            metadata_json="",
        )
        session.add(obj)
        session.commit()
        result = session.get(EvidenceORM, "ev-2").metadata_dict()
        assert result == {}

    def test_malformed_json(self):
        session = _make_session()
        obj = EvidenceORM(
            id="ev-3",
            content="test",
            source="src-3",
            captured_at="2026-01-01T00:00:00Z",
            type="text",
            metadata_json="{bad json",
        )
        session.add(obj)
        session.commit()
        result = session.get(EvidenceORM, "ev-3").metadata_dict()
        assert result["_parse_error"] is True
        assert result["raw"] == "{bad json"


class TestClaimORMEvidenceIdsList:
    def test_valid_json_array(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-1",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='["ev-1", "ev-2", "ev-3"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-1").evidence_ids_list()
        assert result == ["ev-1", "ev-2", "ev-3"]

    def test_empty_array(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-2",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-2").evidence_ids_list()
        assert result == []

    def test_empty_string(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-3",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids="",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-3").evidence_ids_list()
        assert result == []

    def test_malformed_json(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-4",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids="[bad",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-4").evidence_ids_list()
        assert result == []

    def test_json_object_instead_of_array(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-5",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='{"key": "value"}',
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-5").evidence_ids_list()
        assert result == []

    def test_json_string_instead_of_array(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-6",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='"just a string"',
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-6").evidence_ids_list()
        assert result == []


class TestClaimORMMetadataDict:
    def test_valid_json(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-10",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='["ev-1"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
            metadata_json='{"source": "test"}',
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-10").metadata_dict()
        assert result == {"source": "test"}

    def test_empty_string(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-11",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='["ev-1"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
            metadata_json="",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-11").metadata_dict()
        assert result == {}

    def test_malformed_json(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-12",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='["ev-1"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
            metadata_json="not json",
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-12").metadata_dict()
        assert result["_parse_error"] is True

    def test_none_metadata(self):
        session = _make_session()
        obj = ClaimORM(
            id="c-13",
            claim_type="event",
            entity_key="user.event.test",
            content="test",
            confidence=0.8,
            evidence_ids='["ev-1"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
            metadata_json=None,
        )
        session.add(obj)
        session.commit()
        result = session.get(ClaimORM, "c-13").metadata_dict()
        assert result == {}


class TestMemoryLevelTransitionORMDecisionBasis:
    def test_valid_json(self):
        session = _make_session()
        obj = MemoryLevelTransitionORM(
            id="t-1",
            claim_id="c-1",
            from_level="working",
            to_level="long_term",
            reason="auto_promote",
            created_at="2026-01-01T00:00:00Z",
            decision_basis_json='{"access_count": 5}',
        )
        session.add(obj)
        session.commit()
        result = session.get(MemoryLevelTransitionORM, "t-1").decision_basis_dict()
        assert result == {"access_count": 5}

    def test_empty_string(self):
        session = _make_session()
        obj = MemoryLevelTransitionORM(
            id="t-2",
            claim_id="c-1",
            from_level="working",
            to_level="long_term",
            reason="auto_promote",
            created_at="2026-01-01T00:00:00Z",
            decision_basis_json="",
        )
        session.add(obj)
        session.commit()
        result = session.get(MemoryLevelTransitionORM, "t-2").decision_basis_dict()
        assert result is None

    def test_none(self):
        session = _make_session()
        obj = MemoryLevelTransitionORM(
            id="t-3",
            claim_id="c-1",
            from_level="working",
            to_level="long_term",
            reason="auto_promote",
            created_at="2026-01-01T00:00:00Z",
            decision_basis_json=None,
        )
        session.add(obj)
        session.commit()
        result = session.get(MemoryLevelTransitionORM, "t-3").decision_basis_dict()
        assert result is None

    def test_malformed_json(self):
        session = _make_session()
        obj = MemoryLevelTransitionORM(
            id="t-4",
            claim_id="c-1",
            from_level="working",
            to_level="long_term",
            reason="auto_promote",
            created_at="2026-01-01T00:00:00Z",
            decision_basis_json="{broken",
        )
        session.add(obj)
        session.commit()
        result = session.get(MemoryLevelTransitionORM, "t-4").decision_basis_dict()
        assert result["_parse_error"] is True

    def test_json_array_returns_none(self):
        session = _make_session()
        obj = MemoryLevelTransitionORM(
            id="t-5",
            claim_id="c-1",
            from_level="working",
            to_level="long_term",
            reason="auto_promote",
            created_at="2026-01-01T00:00:00Z",
            decision_basis_json="[1, 2, 3]",
        )
        session.add(obj)
        session.commit()
        result = session.get(MemoryLevelTransitionORM, "t-5").decision_basis_dict()
        assert result is None
