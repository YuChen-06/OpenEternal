"""Contract tests for GraphStore.add_relation() write paths.

Tests the idempotency, confidence update, and evidence merge semantics
of the relation write path — critical now that auto-relation extraction
is enabled by default.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.infrastructure.db.graph_store import GraphStore
from openeternal.infrastructure.db.models import Base, ClaimRelationORM


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    sess = session_factory()
    yield sess
    sess.close()


@pytest.fixture
def store(db_session):
    return GraphStore(db_session)


def _seed_claims(db_session, *claim_ids: str) -> None:
    from openeternal.infrastructure.db.models import ClaimORM

    for cid in claim_ids:
        db_session.add(
            ClaimORM(
                id=cid,
                claim_type="fact",
                entity_key="test",
                content=f"claim {cid}",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                memory_level="working",
            )
        )
    db_session.commit()


def _add(
    store,
    *,
    relation_id="rel-1",
    source="c1",
    target="c2",
    rel_type="RELATED_TO",
    confidence=0.6,
    evidence_ids=None,
    inferred_by="system",
    created_at="2026-01-01T00:00:00Z",
    updated_at="2026-01-01T00:00:00Z",
):
    return store.add_relation(
        relation_id=relation_id,
        source_claim_id=source,
        target_claim_id=target,
        relation_type=rel_type,
        confidence=confidence,
        evidence_ids=evidence_ids,
        inferred_by=inferred_by,
        created_at=created_at,
        updated_at=updated_at,
    )


class TestIdempotentWrite:
    def test_same_source_target_type_does_not_duplicate(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        r1 = _add(store, relation_id="rel-1", confidence=0.6)
        r2 = _add(store, relation_id="rel-2", confidence=0.7)

        assert r1.created is True
        assert r2.created is False
        assert r2.updated is True

        count = db_session.query(ClaimRelationORM).count()
        assert count == 1

    def test_different_relation_type_creates_separate(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        r1 = _add(store, relation_id="rel-1", rel_type="RELATED_TO")
        r2 = _add(store, relation_id="rel-2", rel_type="IMPLIES")

        assert r1.created is True
        assert r2.created is True
        assert db_session.query(ClaimRelationORM).count() == 2


class TestConfidenceUpdate:
    def test_higher_confidence_overrides_lower(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", confidence=0.5, inferred_by="system")
        result = _add(store, relation_id="rel-2", confidence=0.8, inferred_by="rule")

        assert result.updated is True
        assert result.relation.confidence == 0.8
        assert result.relation.inferred_by == "rule"

    def test_lower_confidence_does_not_override(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", confidence=0.8, inferred_by="system")
        result = _add(store, relation_id="rel-2", confidence=0.5, inferred_by="rule")

        assert result.updated is True
        assert result.relation.confidence == 0.8
        assert result.relation.inferred_by == "system"

    def test_user_inferred_by_preserved_against_non_user(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", confidence=0.5, inferred_by="user")
        result = _add(store, relation_id="rel-2", confidence=0.9, inferred_by="rule")

        assert result.updated is True
        assert result.relation.confidence == 0.5
        assert result.relation.inferred_by == "user"

    def test_user_can_override_user(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", confidence=0.5, inferred_by="user")
        result = _add(store, relation_id="rel-2", confidence=0.9, inferred_by="user")

        assert result.updated is True
        assert result.relation.confidence == 0.9
        assert result.relation.inferred_by == "user"


class TestEvidenceMerge:
    def test_evidence_ids_merged_on_update(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", evidence_ids=["ev-a", "ev-b"])
        result = _add(store, relation_id="rel-2", evidence_ids=["ev-b", "ev-c"])

        assert set(result.relation.evidence_ids) == {"ev-a", "ev-b", "ev-c"}

    def test_evidence_ids_deduplicated(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", evidence_ids=["ev-a"])
        result = _add(store, relation_id="rel-2", evidence_ids=["ev-a"])

        assert result.relation.evidence_ids == ["ev-a"]

    def test_evidence_ids_preserved_on_confidence_only_update(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        _add(store, relation_id="rel-1", confidence=0.5, evidence_ids=["ev-a"])
        result = _add(store, relation_id="rel-2", confidence=0.3, evidence_ids=["ev-b"])

        # Lower confidence won't update confidence, but evidence still merges
        assert set(result.relation.evidence_ids) == {"ev-a", "ev-b"}


class TestRejectionPaths:
    def test_invalid_relation_type_rejected(self, db_session, store):
        _seed_claims(db_session, "c1", "c2")
        result = _add(store, rel_type="INVALID")

        assert hasattr(result, "reason")
        assert result.reason == "invalid_relation_type"

    def test_missing_claim_endpoint_rejected(self, db_session, store):
        result = _add(store, source="missing", target="also-missing")

        assert hasattr(result, "reason")
        assert result.reason == "missing_claim_endpoint"
