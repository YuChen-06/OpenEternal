"""Contract tests for ClaimStore core write paths.

Tests the persistence roundtrip, state transitions, memory level changes,
search filters, and access stats semantics — the critical write path
for evidence -> claim -> recall -> memory.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.core.memory.model import Claim, ClaimState
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.models import Base, MemoryAccessLogORM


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
    return ClaimStore(db_session)


def _make_claim(
    *,
    claim_id: str = "claim-1",
    claim_type: str = "fact",
    entity_key: str = "person:self",
    content: str = "test content",
    confidence: float = 0.9,
    evidence_ids: list[str] | None = None,
    state: str = ClaimState.ACTIVE.value,
    memory_level: str = "working",
    created_at: str = "2026-01-01T00:00:00Z",
) -> Claim:
    return Claim(
        id=claim_id,
        claim_type=claim_type,
        entity_key=entity_key,
        content=content,
        confidence=confidence,
        evidence_ids=evidence_ids or ["ev-1"],
        state=state,
        created_at=created_at,
        memory_level=memory_level,
    )


class TestInsertAndGetById:
    def test_insert_roundtrip(self, store):
        claim = _make_claim(claim_id="c1", content="hello world")
        store.insert(claim)

        found = store.get_by_id("c1")
        assert found is not None
        assert found.id == "c1"
        assert found.content == "hello world"
        assert found.claim_type == "fact"
        assert found.entity_key == "person:self"
        assert found.confidence == 0.9
        assert found.memory_level == "working"

    def test_get_by_id_returns_none_for_missing(self, store):
        assert store.get_by_id("nonexistent") is None

    def test_insert_preserves_evidence_ids_json(self, store):
        claim = _make_claim(claim_id="c1", evidence_ids=["ev-a", "ev-b"])
        store.insert(claim)

        found = store.get_by_id("c1")
        assert found.evidence_ids_list() == ["ev-a", "ev-b"]

    def test_insert_many_returns_count(self, store):
        claims = [_make_claim(claim_id=f"c{i}", content=f"content {i}") for i in range(3)]
        count = store.insert_many(claims)
        assert count == 3
        assert store.get_by_id("c0") is not None
        assert store.get_by_id("c2") is not None


class TestUpdateState:
    def test_supersede_sets_state_and_superseded_by(self, store):
        store.insert(_make_claim(claim_id="c1"))
        store.update_state("c1", ClaimState.SUPERSEDED.value, superseded_by="c2")

        found = store.get_by_id("c1")
        assert found.state == ClaimState.SUPERSEDED.value
        assert found.superseded_by == "c2"

    def test_flag_claim(self, store):
        store.insert(_make_claim(claim_id="c1"))
        store.update_state("c1", ClaimState.FLAGGED.value)

        found = store.get_by_id("c1")
        assert found.state == ClaimState.FLAGGED.value
        assert found.superseded_by is None

    def test_update_state_noop_for_missing_claim(self, store):
        store.update_state("nonexistent", ClaimState.FLAGGED.value)


class TestSetMemoryLevel:
    def test_change_from_working_to_long_term(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        result = store.set_memory_level("c1", new_level="long_term", reason="test-promotion")

        assert result.found is True
        assert result.changed is True
        assert result.previous_level == "working"
        assert result.current_level == "long_term"

        found = store.get_by_id("c1")
        assert found.memory_level == "long_term"

    def test_same_level_returns_unchanged(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        result = store.set_memory_level("c1", new_level="working", reason="test-noop")

        assert result.found is True
        assert result.changed is False
        assert result.previous_level == "working"
        assert result.current_level == "working"

    def test_missing_claim_returns_not_found(self, store):
        result = store.set_memory_level("nonexistent", new_level="long_term", reason="test")
        assert result.found is False
        assert result.changed is False

    def test_creates_transition_log_entry(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        store.set_memory_level(
            "c1",
            new_level="long_term",
            reason="promotion-test",
            triggered_by="auto",
            decision_basis={"confidence": 0.9},
        )

        transitions = store.list_transitions(claim_id="c1")
        assert len(transitions) == 1
        assert transitions[0].from_level == "working"
        assert transitions[0].to_level == "long_term"
        assert transitions[0].reason == "promotion-test"
        assert transitions[0].triggered_by == "auto"

    def test_promoted_from_recorded(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="session"))
        store.set_memory_level(
            "c1",
            new_level="working",
            reason="auto-promotion",
            promoted_from="session",
        )

        found = store.get_by_id("c1")
        assert found.promoted_from == "session"


class TestSearchFilters:
    def test_filter_by_claim_type(self, store):
        store.insert(_make_claim(claim_id="c1", claim_type="fact"))
        store.insert(_make_claim(claim_id="c2", claim_type="preference"))
        store.insert(_make_claim(claim_id="c3", claim_type="fact"))

        results = store.search(claim_type="fact")
        assert len(results) == 2
        assert all(r.claim_type == "fact" for r in results)

    def test_filter_by_entity_key(self, store):
        store.insert(_make_claim(claim_id="c1", entity_key="person:self"))
        store.insert(_make_claim(claim_id="c2", entity_key="person:other"))
        store.insert(_make_claim(claim_id="c3", entity_key="person:self"))

        results = store.search(entity_key="person:self")
        assert len(results) == 2
        assert all(r.entity_key == "person:self" for r in results)

    def test_filter_by_memory_level(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        store.insert(_make_claim(claim_id="c2", memory_level="long_term"))
        store.insert(_make_claim(claim_id="c3", memory_level="working"))

        results = store.search(memory_level="long_term")
        assert len(results) == 1
        assert results[0].memory_level == "long_term"

    def test_combined_filters(self, store):
        store.insert(_make_claim(claim_id="c1", claim_type="fact", entity_key="person:self"))
        store.insert(_make_claim(claim_id="c2", claim_type="fact", entity_key="person:other"))
        store.insert(_make_claim(claim_id="c3", claim_type="preference", entity_key="person:self"))

        results = store.search(claim_type="fact", entity_key="person:self")
        assert len(results) == 1
        assert results[0].id == "c1"

    def test_limit_respected(self, store):
        for i in range(5):
            store.insert(_make_claim(claim_id=f"c{i}"))

        results = store.search(limit=3)
        assert len(results) == 3


class TestUpdateAccessStats:
    def test_increments_access_count(self, store):
        store.insert(_make_claim(claim_id="c1"))

        store.update_access_stats("c1", accessed_at="2026-06-01T12:00:00Z")
        found = store.get_by_id("c1")
        assert found.access_count == 1
        assert found.last_accessed_at == "2026-06-01T12:00:00Z"

    def test_increments_multiple_times(self, store):
        store.insert(_make_claim(claim_id="c1"))

        store.update_access_stats("c1", accessed_at="2026-06-01T12:00:00Z")
        store.update_access_stats("c1", accessed_at="2026-06-01T13:00:00Z")
        found = store.get_by_id("c1")
        assert found.access_count == 2
        assert found.last_accessed_at == "2026-06-01T13:00:00Z"

    def test_creates_access_log_entry(self, db_session, store):
        store.insert(_make_claim(claim_id="c1"))
        store.update_access_stats("c1", accessed_at="2026-06-01T12:00:00Z")

        logs = db_session.query(MemoryAccessLogORM).all()
        assert len(logs) == 1
        assert logs[0].claim_id == "c1"
        assert logs[0].access_type == "recall"

    def test_no_log_for_missing_claim(self, db_session, store):
        result = store.update_access_stats("nonexistent")
        assert result is False
        assert db_session.query(MemoryAccessLogORM).count() == 0


class TestListClaimedEvidenceIds:
    def test_returns_all_active_evidence_ids(self, store):
        store.insert(_make_claim(claim_id="c1", evidence_ids=["ev-a", "ev-b"]))
        store.insert(_make_claim(claim_id="c2", evidence_ids=["ev-b", "ev-c"]))

        claimed = store.list_claimed_evidence_ids()
        assert claimed == {"ev-a", "ev-b", "ev-c"}

    def test_excludes_non_active_claims(self, store):
        store.insert(_make_claim(claim_id="c1", evidence_ids=["ev-active"]))
        store.insert(
            _make_claim(
                claim_id="c2",
                evidence_ids=["ev-superseded"],
                state=ClaimState.SUPERSEDED.value,
            )
        )

        claimed = store.list_claimed_evidence_ids(state=ClaimState.ACTIVE.value)
        assert "ev-active" in claimed
        assert "ev-superseded" not in claimed


class TestStatsByLevel:
    def test_empty_returns_empty_dict(self, store):
        assert store.stats_by_level() == {}

    def test_single_level(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        store.insert(_make_claim(claim_id="c2", memory_level="working"))
        stats = store.stats_by_level()
        assert stats == {"working": 2}

    def test_multiple_levels(self, store):
        store.insert(_make_claim(claim_id="c1", memory_level="working"))
        store.insert(_make_claim(claim_id="c2", memory_level="long_term"))
        store.insert(_make_claim(claim_id="c3", memory_level="session"))
        stats = store.stats_by_level()
        assert stats["working"] == 1
        assert stats["long_term"] == 1
        assert stats["session"] == 1


class TestStatsByState:
    def test_empty_returns_empty_dict(self, store):
        assert store.stats_by_state() == {}

    def test_single_state(self, store):
        store.insert(_make_claim(claim_id="c1", state=ClaimState.ACTIVE.value))
        stats = store.stats_by_state()
        assert stats == {"active": 1}

    def test_multiple_states(self, store):
        store.insert(_make_claim(claim_id="c1", state=ClaimState.ACTIVE.value))
        store.insert(_make_claim(claim_id="c2", state=ClaimState.SUPERSEDED.value))
        stats = store.stats_by_state()
        assert stats["active"] == 1
        assert stats["superseded"] == 1


class TestTransitionLogStats:
    def test_empty_returns_empty_dict(self, store):
        assert store.transition_log_stats() == {}

    def test_returns_transition_counts(self, db_session, store):
        from openeternal.infrastructure.db.models import MemoryLevelTransitionORM

        db_session.add(
            MemoryLevelTransitionORM(
                id="t1",
                claim_id="c1",
                from_level="working",
                to_level="long_term",
                reason="auto_promote",
                triggered_by="system",
                created_at="2026-05-04T10:00:00Z",
            )
        )
        db_session.add(
            MemoryLevelTransitionORM(
                id="t2",
                claim_id="c2",
                from_level="working",
                to_level="long_term",
                reason="auto_promote",
                triggered_by="system",
                created_at="2026-05-04T11:00:00Z",
            )
        )
        db_session.add(
            MemoryLevelTransitionORM(
                id="t3",
                claim_id="c3",
                from_level="long_term",
                to_level="working",
                reason="auto_demote",
                triggered_by="system",
                created_at="2026-05-04T12:00:00Z",
            )
        )
        db_session.commit()

        stats = store.transition_log_stats(days=30, now_iso="2026-05-04T12:00:00Z")
        assert stats["working->long_term"] == 2
        assert stats["long_term->working"] == 1


class TestAccessLogStats:
    def test_empty_returns_empty_list(self, store):
        assert store.access_log_stats() == []

    def test_returns_top_accessed_claims(self, db_session, store):
        from openeternal.infrastructure.db.models import MemoryAccessLogORM

        for i in range(5):
            db_session.add(
                MemoryAccessLogORM(
                    id=f"a-{i}",
                    claim_id="c1",
                    access_type="recall",
                    track_access=True,
                    created_at="2026-05-04T10:00:00Z",
                )
            )
        for i in range(3):
            db_session.add(
                MemoryAccessLogORM(
                    id=f"b-{i}",
                    claim_id="c2",
                    access_type="recall",
                    track_access=True,
                    created_at="2026-05-04T10:00:00Z",
                )
            )
        db_session.commit()

        stats = store.access_log_stats(days=30, now_iso="2026-05-04T12:00:00Z")
        assert len(stats) == 2
        assert stats[0]["claim_id"] == "c1"
        assert stats[0]["access_count"] == 5
        assert stats[1]["claim_id"] == "c2"
        assert stats[1]["access_count"] == 3

    def test_respects_limit(self, db_session, store):
        from openeternal.infrastructure.db.models import MemoryAccessLogORM

        for i in range(10):
            db_session.add(
                MemoryAccessLogORM(
                    id=f"a-{i}",
                    claim_id=f"c{i}",
                    access_type="recall",
                    track_access=True,
                    created_at="2026-05-04T10:00:00Z",
                )
            )
        db_session.commit()

        stats = store.access_log_stats(days=30, now_iso="2026-05-04T12:00:00Z", limit=3)
        assert len(stats) == 3


class TestGetActiveRelationByScopeKey:
    def test_empty_returns_empty(self, store):
        assert store.get_active_relation_by_scope_key("scope:1") == []

    def test_returns_matching_relation_claims(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                claim_type="relation",
                entity_key="user.relation.scope.1",
                state=ClaimState.ACTIVE.value,
            )
        )
        results = store.get_active_relation_by_scope_key("user.relation.scope.1")
        assert len(results) == 1
        assert results[0].id == "c1"

    def test_prefix_match(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                claim_type="relation",
                entity_key="user.relation.scope.1.child",
                state=ClaimState.ACTIVE.value,
            )
        )
        results = store.get_active_relation_by_scope_key("user.relation.scope.1")
        assert len(results) == 1

    def test_excludes_non_active(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                claim_type="relation",
                entity_key="user.relation.scope.1",
                state=ClaimState.SUPERSEDED.value,
            )
        )
        results = store.get_active_relation_by_scope_key("user.relation.scope.1")
        assert len(results) == 0

    def test_excludes_non_relation_type(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                claim_type="fact",
                entity_key="user.relation.scope.1",
                state=ClaimState.ACTIVE.value,
            )
        )
        results = store.get_active_relation_by_scope_key("user.relation.scope.1")
        assert len(results) == 0

    def test_empty_scope_key_returns_empty(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                claim_type="relation",
                entity_key="user.relation.scope.1",
                state=ClaimState.ACTIVE.value,
            )
        )
        assert store.get_active_relation_by_scope_key("") == []
        assert store.get_active_relation_by_scope_key("  ") == []

    def test_empty_when_no_claims(self, store):
        assert store.list_claimed_evidence_ids() == set()


class TestFindSimilarClaims:
    def test_empty_when_no_claims(self, store):
        assert store.find_similar_claims(entity_key="person:self") == []

    def test_empty_when_single_claim(self, store):
        store.insert(_make_claim(claim_id="c1", content="hello world"))
        assert store.find_similar_claims(entity_key="person:self") == []

    def test_groups_similar_claims(self, store):
        # Jaccard: 5/6 ≈ 0.83 > 0.8 threshold
        store.insert(_make_claim(claim_id="c1", content="Alice went to the park today"))
        store.insert(_make_claim(claim_id="c2", content="Alice went to the park today again"))
        groups = store.find_similar_claims(entity_key="person:self")
        assert len(groups) == 1
        assert len(groups[0]) == 2
        ids = {c.id for c in groups[0]}
        assert ids == {"c1", "c2"}

    def test_dissimilar_claims_not_grouped(self, store):
        store.insert(_make_claim(claim_id="c1", content="Alice went to the park"))
        store.insert(_make_claim(claim_id="c2", content="Bob discussed quantum physics"))
        groups = store.find_similar_claims(entity_key="person:self")
        assert groups == []

    def test_threshold_affects_grouping(self, store):
        # Jaccard: 4/6 ≈ 0.67
        store.insert(_make_claim(claim_id="c1", content="Alice went to the park today"))
        store.insert(_make_claim(claim_id="c2", content="Alice went to the park yesterday"))
        # With high threshold, should not group (0.67 < 0.8)
        groups_high = store.find_similar_claims(entity_key="person:self", threshold=0.8)
        # With low threshold, should group (0.67 > 0.5)
        groups_low = store.find_similar_claims(entity_key="person:self", threshold=0.5)
        assert len(groups_high) == 0
        assert len(groups_low) == 1

    def test_excludes_non_active(self, store):
        store.insert(_make_claim(claim_id="c1", content="Alice went to the park today"))
        store.insert(
            _make_claim(
                claim_id="c2",
                content="Alice went to the park today again",
                state=ClaimState.SUPERSEDED.value,
            )
        )
        groups = store.find_similar_claims(entity_key="person:self")
        assert groups == []

    def test_excludes_different_entity_key(self, store):
        store.insert(
            _make_claim(
                claim_id="c1",
                content="Alice went to the park today",
                entity_key="person:alice",
            )
        )
        store.insert(
            _make_claim(
                claim_id="c2",
                content="Alice went to the park today again",
                entity_key="person:bob",
            )
        )
        groups = store.find_similar_claims(entity_key="person:alice")
        assert groups == []

    def test_multiple_groups(self, store):
        # Group 1: park-related (Jaccard ~0.83)
        store.insert(_make_claim(claim_id="c1", content="Alice went to the park today"))
        store.insert(_make_claim(claim_id="c2", content="Alice went to the park today again"))
        # Group 2: project-related (Jaccard ~0.83)
        store.insert(_make_claim(claim_id="c3", content="Bob finished the project deadline"))
        store.insert(_make_claim(claim_id="c4", content="Bob finished the project deadline today"))
        groups = store.find_similar_claims(entity_key="person:self")
        assert len(groups) == 2
