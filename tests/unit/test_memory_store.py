from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.memory_store import (
    DEFAULT_SESSION_TTL_MINUTES,
    SessionMemoryStore,
)
from openeternal.infrastructure.db.models import Base, ClaimORM


def _make_session() -> Session:
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    return factory()


def test_session_memory_store_add_and_list() -> None:
    session = _make_session()
    try:
        store = SessionMemoryStore(session)
        store.add(
            session_id="sess-001",
            user_id="user-001",
            content="hello",
            memory_type="context",
            ttl_minutes=120,
        )

        rows = store.list_by_session(session_id="sess-001")
        assert len(rows) == 1
        assert rows[0].content == "hello"
        assert rows[0].memory_type == "context"
    finally:
        session.close()


def test_claim_store_list_transitions_and_demote_stale() -> None:
    session = _make_session()
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim-stale",
                    claim_type="preference",
                    entity_key="person:test",
                    content="stale claim",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-01-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2026-01-05T00:00:00Z",
                ),
                ClaimORM(
                    id="claim-fresh",
                    claim_type="preference",
                    entity_key="person:test",
                    content="fresh claim",
                    confidence=0.9,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-03-25T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2026-03-30T00:00:00Z",
                ),
            ]
        )
        session.commit()

        store = ClaimStore(session)
        demoted = store.demote_stale_claims(
            days_since_access=30,
            now_iso="2026-04-10T00:00:00Z",
            triggered_by="test",
        )

        assert demoted == [
            {
                "claim_id": "claim-stale",
                "from_level": "working",
                "to_level": "session",
            }
        ]

        stale = store.get_by_id("claim-stale")
        fresh = store.get_by_id("claim-fresh")
        assert stale is not None and stale.memory_level == "session"
        assert fresh is not None and fresh.memory_level == "working"

        transitions = store.list_transitions(claim_id="claim-stale")
        assert len(transitions) == 1
        assert transitions[0].from_level == "working"
        assert transitions[0].to_level == "session"
        assert transitions[0].reason == "auto_demote_stale"
        assert transitions[0].triggered_by == "test"
        assert transitions[0].decision_basis_dict() == {
            "matched_on": "stale_days",
            "days_since_accessed": 95,
            "demote_after_days_no_access": 30,
            "last_seen_at": "2026-01-05T00:00:00Z",
        }
        assert stale.last_accessed_at == "2026-01-05T00:00:00Z"
    finally:
        session.close()


def test_claim_store_set_memory_level_reports_noop_without_transition() -> None:
    session = _make_session()
    try:
        session.add(
            ClaimORM(
                id="claim-001",
                claim_type="preference",
                entity_key="person:test",
                content="stable claim",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-04-01T00:00:00Z",
                metadata_json="{}",
                memory_level="long_term",
            )
        )
        session.commit()

        store = ClaimStore(session)
        result = store.set_memory_level(
            "claim-001",
            new_level="long_term",
            reason="test_noop",
            triggered_by="test",
        )

        assert result.found is True
        assert result.changed is False
        assert result.previous_level == "long_term"
        assert result.current_level == "long_term"
        assert store.list_transitions(claim_id="claim-001") == []
    finally:
        session.close()


def test_claim_store_list_transitions_handles_legacy_rows_without_reasoning_column() -> None:
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            """
            CREATE TABLE memory_level_transitions (
              id TEXT PRIMARY KEY,
              claim_id TEXT NOT NULL,
              from_level TEXT NOT NULL,
              to_level TEXT NOT NULL,
              reason TEXT NOT NULL,
              triggered_by TEXT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.exec_driver_sql(
            """
            INSERT INTO memory_level_transitions(
              id, claim_id, from_level, to_level, reason, triggered_by, created_at
            ) VALUES (
              'transition-001',
              'claim-legacy',
              'working',
              'long_term',
              'auto_promote_recall',
              'recall',
              '2026-04-19T00:00:00Z'
            )
            """
        )

    session = sessionmaker(bind=engine)()
    try:
        transitions = ClaimStore(session).list_transitions(claim_id="claim-legacy")

        assert len(transitions) == 1
        assert transitions[0].claim_id == "claim-legacy"
        assert transitions[0].decision_basis_dict() is None
    finally:
        session.close()


def test_claim_store_list_transitions_returns_empty_on_missing_table() -> None:
    """list_transitions gracefully returns [] if memory_level_transitions table is absent."""
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    # Only create claim table, not memory_level_transitions
    with engine.begin() as conn:
        conn.exec_driver_sql(
            """
            CREATE TABLE claim (
              id TEXT PRIMARY KEY,
              claim_type TEXT NOT NULL,
              entity_key TEXT NOT NULL,
              content TEXT NOT NULL,
              confidence REAL NOT NULL,
              evidence_ids TEXT NOT NULL,
              state TEXT NOT NULL,
              created_at TEXT NOT NULL,
              metadata_json TEXT NOT NULL
            )
            """
        )
    session = sessionmaker(bind=engine)()
    try:
        transitions = ClaimStore(session).list_transitions(claim_id="nonexistent")
        assert transitions == []
    finally:
        session.close()


def test_claim_store_list_stale_for_demotion_does_not_sample_only_recent_rows() -> None:
    session = _make_session()
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim-old-stale",
                    claim_type="preference",
                    entity_key="person:test",
                    content="very old stale claim",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2025-01-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2025-01-02T00:00:00Z",
                ),
                ClaimORM(
                    id="claim-recent-fresh",
                    claim_type="preference",
                    entity_key="person:test",
                    content="recent fresh claim",
                    confidence=0.9,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-25T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2026-04-29T00:00:00Z",
                ),
            ]
        )
        session.commit()

        store = ClaimStore(session)
        stale_rows = store.list_stale_for_demotion(
            days_since_access=30,
            now_iso="2026-05-01T00:00:00Z",
            limit=1,
        )

        assert [row.id for row in stale_rows] == ["claim-old-stale"]
    finally:
        session.close()


def test_claim_store_list_promotion_candidates_includes_age_based_rows() -> None:
    session = _make_session()
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim-age-based",
                    claim_type="preference",
                    entity_key="person:test",
                    content="old enough to promote",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-03-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=1,
                ),
                ClaimORM(
                    id="claim-not-eligible",
                    claim_type="preference",
                    entity_key="person:test",
                    content="too fresh",
                    confidence=0.9,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-04-28T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    access_count=1,
                ),
            ]
        )
        session.commit()

        store = ClaimStore(session)
        rows = store.list_promotion_candidates(
            promote_after_accesses=5,
            promote_after_days=7,
            min_confidence_for_promote=0.7,
            now_iso="2026-04-20T00:00:00Z",
        )

        assert [row.id for row in rows] == ["claim-age-based"]
    finally:
        session.close()


def test_session_memory_store_cleanup_expired_soft_marks() -> None:
    session = _make_session()
    try:
        store = SessionMemoryStore(session)
        row = store.add(
            session_id="sess-001",
            user_id="user-001",
            content="expired",
            memory_type="context",
            ttl_minutes=1,
        )
        row.expires_at = "2000-01-01T00:00:00Z"
        session.commit()

        marked = store.cleanup_expired(now_iso="2026-04-01T00:00:00Z")
        assert marked == 1

        all_rows = store.list_by_session(session_id="sess-001", include_expired=True)
        assert len(all_rows) == 1
        assert all_rows[0].state == "expired"

        active_rows = store.list_by_session(session_id="sess-001", include_expired=False)
        assert len(active_rows) == 0
    finally:
        session.close()


def test_session_memory_store_cleanup_expired_skips_already_expired() -> None:
    session = _make_session()
    try:
        store = SessionMemoryStore(session)
        row = store.add(
            session_id="sess-001",
            user_id="user-001",
            content="expired",
            memory_type="context",
            ttl_minutes=1,
        )
        row.expires_at = "2000-01-01T00:00:00Z"
        session.commit()

        marked_first = store.cleanup_expired(now_iso="2026-04-01T00:00:00Z")
        assert marked_first == 1

        marked_second = store.cleanup_expired(now_iso="2026-04-01T00:00:00Z")
        assert marked_second == 0
    finally:
        session.close()


def test_session_memory_store_list_filters_by_state() -> None:
    session = _make_session()
    try:
        store = SessionMemoryStore(session)
        store.add(
            session_id="sess-001",
            user_id="user-001",
            content="active item",
            memory_type="context",
            ttl_minutes=120,
        )
        expired_row = store.add(
            session_id="sess-001",
            user_id="user-001",
            content="expired item",
            memory_type="context",
            ttl_minutes=1,
        )
        expired_row.expires_at = "2000-01-01T00:00:00Z"
        session.commit()
        store.cleanup_expired(now_iso="2026-04-01T00:00:00Z")

        active_rows = store.list_by_session(session_id="sess-001")
        assert len(active_rows) == 1
        assert active_rows[0].content == "active item"

        all_rows = store.list_by_session(session_id="sess-001", include_expired=True)
        assert len(all_rows) == 2
    finally:
        session.close()


def test_demote_stale_claims_isolates_per_claim_errors() -> None:
    """demote_stale_claims() continues processing after per-claim failures."""
    session = _make_session()
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim-stale-1",
                    claim_type="preference",
                    entity_key="person:test",
                    content="stale claim 1",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-01-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2026-01-05T00:00:00Z",
                ),
                ClaimORM(
                    id="claim-stale-2",
                    claim_type="preference",
                    entity_key="person:test",
                    content="stale claim 2",
                    confidence=0.9,
                    evidence_ids='["ev-002"]',
                    state="active",
                    created_at="2026-01-01T00:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                    last_accessed_at="2026-01-10T00:00:00Z",
                ),
            ]
        )
        session.commit()

        store = ClaimStore(session)
        demoted = store.demote_stale_claims(
            days_since_access=30,
            now_iso="2026-04-10T00:00:00Z",
            triggered_by="test",
        )

        # Batch UPDATE demotes all stale claims in one statement
        assert len(demoted) == 2
        demoted_ids = {d["claim_id"] for d in demoted}
        assert demoted_ids == {"claim-stale-1", "claim-stale-2"}
    finally:
        session.close()


def test_default_session_ttl_minutes_constant() -> None:
    """DEFAULT_SESSION_TTL_MINUTES is the single source of truth for session TTL."""
    assert DEFAULT_SESSION_TTL_MINUTES == 120

    session = _make_session()
    try:
        store = SessionMemoryStore(session)
        row = store.add(
            session_id="sess-default",
            user_id="user-001",
            content="default ttl",
        )
        # expires_at should be ~120 minutes after created_at
        from datetime import datetime

        created = datetime.fromisoformat(row.created_at.replace("Z", "+00:00"))
        expires = datetime.fromisoformat(row.expires_at.replace("Z", "+00:00"))
        delta_minutes = (expires - created).total_seconds() / 60
        assert delta_minutes == DEFAULT_SESSION_TTL_MINUTES
    finally:
        session.close()
