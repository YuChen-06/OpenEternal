from __future__ import annotations

import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.core.memory import Claim
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.models import Base, ClaimORM, PersonORM


def test_search_filters_memory_level_column() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    session.add_all(
        [
            ClaimORM(
                id="claim-working",
                claim_type="preference",
                entity_key="person:john",
                content="working level",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-04-01T00:00:00Z",
                memory_level="working",
                metadata_json=json.dumps({"memory_level": "long_term"}, ensure_ascii=False),
            ),
            ClaimORM(
                id="claim-long-term",
                claim_type="preference",
                entity_key="person:john",
                content="long term level",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-04-01T00:01:00Z",
                memory_level="long_term",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
        ]
    )
    session.commit()

    store = ClaimStore(session)
    results = store.search(memory_level="long_term", limit=10)

    assert [row.id for row in results] == ["claim-long-term"]


def test_find_exact_active_duplicate_normalizes_case_and_whitespace() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    session.add(
        ClaimORM(
            id="claim-existing",
            claim_type="preference",
            entity_key="person:john",
            content=" John   likes coffee ",
            confidence=0.9,
            evidence_ids='["ev-001"]',
            state="active",
            created_at="2026-04-01T00:00:00Z",
            memory_level="working",
            metadata_json=json.dumps({}, ensure_ascii=False),
        )
    )
    session.commit()

    duplicate = Claim(
        id="claim-new",
        claim_type="preference",
        entity_key="person:john",
        content="john likes COFFEE",
        confidence=0.9,
        evidence_ids=["ev-002"],
        created_at="2026-04-01T00:01:00Z",
    )

    found = ClaimStore(session).find_exact_active_duplicate(duplicate)

    assert found is not None
    assert found.id == "claim-existing"


def test_find_exact_active_duplicate_ignores_distinct_content() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    session.add(
        ClaimORM(
            id="claim-existing",
            claim_type="preference",
            entity_key="person:john",
            content="John likes coffee",
            confidence=0.9,
            evidence_ids='["ev-001"]',
            state="active",
            created_at="2026-04-01T00:00:00Z",
            memory_level="working",
            metadata_json=json.dumps({}, ensure_ascii=False),
        )
    )
    session.commit()

    distinct = Claim(
        id="claim-new",
        claim_type="preference",
        entity_key="person:john",
        content="John likes tea",
        confidence=0.9,
        evidence_ids=["ev-002"],
        created_at="2026-04-01T00:01:00Z",
    )

    assert ClaimStore(session).find_exact_active_duplicate(distinct) is None


def test_merge_evidence_ids_preserves_existing_order_and_deduplicates() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    session.add(
        ClaimORM(
            id="claim-existing",
            claim_type="preference",
            entity_key="person:john",
            content="John likes coffee",
            confidence=0.9,
            evidence_ids='["ev-001", "ev-002"]',
            state="active",
            created_at="2026-04-01T00:00:00Z",
            memory_level="working",
            metadata_json=json.dumps({}, ensure_ascii=False),
        )
    )
    session.commit()

    merged = ClaimStore(session).merge_evidence_ids(
        "claim-existing",
        ["ev-002", "ev-003", "ev-001", "ev-004"],
    )

    assert merged.evidence_ids_list() == ["ev-001", "ev-002", "ev-003", "ev-004"]


def test_list_for_person_recall_batches_large_evidence_sets_and_preserves_order() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    session.add_all(
        [
            ClaimORM(
                id="claim-direct",
                claim_type="person_attribute",
                entity_key="person:self",
                content="direct person claim",
                confidence=0.9,
                evidence_ids='["ev-0001"]',
                state="active",
                created_at="2026-04-01T00:00:01Z",
                memory_level="working",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
            ClaimORM(
                id="claim-overlap-early",
                claim_type="topic",
                entity_key="topic:tea",
                content="tea topic claim",
                confidence=0.8,
                evidence_ids='["ev-0001", "ev-0201"]',
                state="active",
                created_at="2026-04-01T00:00:02Z",
                memory_level="working",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
            ClaimORM(
                id="claim-other-person",
                claim_type="person_attribute",
                entity_key="person:other",
                content="other person on shared evidence",
                confidence=0.7,
                evidence_ids='["ev-0500"]',
                state="active",
                created_at="2026-04-01T00:00:03Z",
                memory_level="working",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
            ClaimORM(
                id="claim-overlap-late",
                claim_type="topic",
                entity_key="topic:project",
                content="late overlap claim",
                confidence=0.6,
                evidence_ids='["ev-1001"]',
                state="active",
                created_at="2026-04-01T00:00:04Z",
                memory_level="working",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
            ClaimORM(
                id="claim-unrelated",
                claim_type="topic",
                entity_key="topic:none",
                content="unrelated claim",
                confidence=0.5,
                evidence_ids='["ev-9999"]',
                state="active",
                created_at="2026-04-01T00:00:05Z",
                memory_level="working",
                metadata_json=json.dumps({}, ensure_ascii=False),
            ),
        ]
    )
    session.commit()

    evidence_ids = {f"ev-{index:04d}" for index in range(1, 1002)}
    results = ClaimStore(session).list_for_person_recall(
        person_key="person:self",
        evidence_ids=evidence_ids,
    )

    assert [row.id for row in results] == [
        "claim-direct",
        "claim-overlap-early",
        "claim-other-person",
        "claim-overlap-late",
    ]


# ---------------------------------------------------------------------------
# Helper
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
            )
        )
    session.commit()


# ---------------------------------------------------------------------------
# insert / insert_many
# ---------------------------------------------------------------------------


def test_insert_creates_claim() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = Claim(
        id="cl-insert-001",
        claim_type="fact",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids=["ev-001"],
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
    )
    store.insert(claim)
    result = store.get_by_id("cl-insert-001")
    assert result is not None
    assert result.content == "Alice likes coffee"
    assert result.memory_level == "working"


def test_insert_many_creates_multiple() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claims = [
        Claim(
            id=f"cl-batch-{i}",
            claim_type="fact",
            entity_key="person:bob",
            content=f"Claim {i}",
            confidence=0.8,
            evidence_ids=[f"ev-{i}"],
            state="active",
            created_at=f"2026-01-0{i + 1}T00:00:00Z",
            memory_level="working",
        )
        for i in range(3)
    ]
    count = store.insert_many(claims)
    assert count == 3
    assert store.get_by_id("cl-batch-0") is not None
    assert store.get_by_id("cl-batch-2") is not None


# ---------------------------------------------------------------------------
# get_active_by_entity_key
# ---------------------------------------------------------------------------


def test_get_active_by_entity_key_returns_active_only() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-active", "entity_key": "person:alice", "state": "active"},
            {"id": "cl-flagged", "entity_key": "person:alice", "state": "flagged"},
            {"id": "cl-other", "entity_key": "person:bob", "state": "active"},
        ],
    )
    store = ClaimStore(session)
    results = store.get_active_by_entity_key("person:alice")
    assert len(results) == 1
    assert results[0].id == "cl-active"


# ---------------------------------------------------------------------------
# list_claimed_evidence_ids
# ---------------------------------------------------------------------------


def test_list_claimed_evidence_ids() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-1", "evidence_ids": ["ev-a", "ev-b"]},
            {"id": "cl-2", "evidence_ids": ["ev-b", "ev-c"]},
        ],
    )
    store = ClaimStore(session)
    claimed = store.list_claimed_evidence_ids()
    assert claimed == {"ev-a", "ev-b", "ev-c"}


def test_list_claimed_evidence_ids_filters_by_state() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-1", "evidence_ids": ["ev-a"], "state": "active"},
            {"id": "cl-2", "evidence_ids": ["ev-b"], "state": "flagged"},
        ],
    )
    store = ClaimStore(session)
    claimed = store.list_claimed_evidence_ids(state="active")
    assert claimed == {"ev-a"}


# ---------------------------------------------------------------------------
# list_recent
# ---------------------------------------------------------------------------


def test_list_recent_orders_by_created_at() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-old", "created_at": "2026-01-01T00:00:00Z"},
            {"id": "cl-new", "created_at": "2026-06-01T00:00:00Z"},
        ],
    )
    store = ClaimStore(session)
    results = store.list_recent(limit=10)
    assert results[0].id == "cl-new"
    assert results[1].id == "cl-old"


def test_list_recent_filters_by_state() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-1", "state": "active"},
            {"id": "cl-2", "state": "flagged"},
        ],
    )
    store = ClaimStore(session)
    results = store.list_recent(state="active")
    assert len(results) == 1
    assert results[0].id == "cl-1"


# ---------------------------------------------------------------------------
# update_state
# ---------------------------------------------------------------------------


def test_update_state_changes_state() -> None:
    session = _make_session()
    _seed_claims(session, [{"id": "cl-1", "state": "active"}])
    store = ClaimStore(session)
    store.update_state("cl-1", "flagged", superseded_by="cl-2")
    claim = store.get_by_id("cl-1")
    assert claim.state == "flagged"
    assert claim.superseded_by == "cl-2"


# ---------------------------------------------------------------------------
# update_access_stats
# ---------------------------------------------------------------------------


def test_update_access_stats_increments_count() -> None:
    session = _make_session()
    _seed_claims(session, [{"id": "cl-1"}])
    store = ClaimStore(session)
    result = store.update_access_stats("cl-1", accessed_at="2026-06-01T12:00:00Z")
    assert result is True
    claim = store.get_by_id("cl-1")
    assert claim.access_count == 1
    assert claim.last_accessed_at == "2026-06-01T12:00:00Z"


def test_update_access_stats_returns_false_for_missing() -> None:
    session = _make_session()
    store = ClaimStore(session)
    result = store.update_access_stats("nonexistent")
    assert result is False


# ---------------------------------------------------------------------------
# set_memory_level
# ---------------------------------------------------------------------------


def test_set_memory_level_changes_level() -> None:
    session = _make_session()
    _seed_claims(session, [{"id": "cl-1", "memory_level": "working"}])
    store = ClaimStore(session)
    result = store.set_memory_level("cl-1", new_level="long_term", reason="test")
    assert result.found is True
    assert result.changed is True
    assert result.previous_level == "working"
    assert result.current_level == "long_term"


def test_set_memory_level_no_change_same_level() -> None:
    session = _make_session()
    _seed_claims(session, [{"id": "cl-1", "memory_level": "working"}])
    store = ClaimStore(session)
    result = store.set_memory_level("cl-1", new_level="working", reason="test")
    assert result.found is True
    assert result.changed is False


def test_set_memory_level_not_found() -> None:
    session = _make_session()
    store = ClaimStore(session)
    result = store.set_memory_level("nonexistent", new_level="working", reason="test")
    assert result.found is False
    assert result.changed is False


# ---------------------------------------------------------------------------
# stats_by_level / stats_by_state
# ---------------------------------------------------------------------------


def test_stats_by_level() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-1", "memory_level": "working"},
            {"id": "cl-2", "memory_level": "working"},
            {"id": "cl-3", "memory_level": "long_term"},
        ],
    )
    store = ClaimStore(session)
    stats = store.stats_by_level()
    assert stats["working"] == 2
    assert stats["long_term"] == 1


def test_stats_by_state() -> None:
    session = _make_session()
    _seed_claims(
        session,
        [
            {"id": "cl-1", "state": "active"},
            {"id": "cl-2", "state": "active"},
            {"id": "cl-3", "state": "flagged"},
        ],
    )
    store = ClaimStore(session)
    stats = store.stats_by_state()
    assert stats["active"] == 2
    assert stats["flagged"] == 1


# ---------------------------------------------------------------------------
# entity_key namespace validation
# ---------------------------------------------------------------------------


def _make_claim(entity_key: str = "person:alice", **kwargs) -> Claim:
    defaults = {
        "id": "cl-test",
        "claim_type": "fact",
        "entity_key": entity_key,
        "content": "test content",
        "confidence": 0.9,
        "evidence_ids": ["ev-001"],
        "state": "active",
        "created_at": "2026-01-01T00:00:00Z",
        "memory_level": "working",
    }
    defaults.update(kwargs)
    return Claim(**defaults)


def test_insert_strips_entity_key_whitespace() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="  person:alice  ")
    store.insert(claim)
    result = store.get_by_id("cl-test")
    assert result is not None
    assert result.entity_key == "person:alice"


def test_insert_rejects_empty_entity_key() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="  ")
    import pytest

    with pytest.raises(ValueError, match="must not be empty"):
        store.insert(claim)


def test_insert_rejects_invalid_prefix() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="persn:alice")
    import pytest

    with pytest.raises(ValueError, match="must start with one of"):
        store.insert(claim)


def test_insert_accepts_person_prefix() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="person:bob", id="cl-person")
    store.insert(claim)
    assert store.get_by_id("cl-person") is not None


def test_insert_accepts_user_prefix() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="user.food.preference", id="cl-user")
    store.insert(claim)
    assert store.get_by_id("cl-user") is not None


def test_insert_accepts_topic_prefix() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="topic:python", id="cl-topic")
    store.insert(claim)
    assert store.get_by_id("cl-topic") is not None


def test_insert_rejects_unknown_prefix() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(entity_key="org:company")
    import pytest

    with pytest.raises(ValueError, match="must start with one of"):
        store.insert(claim)


def test_insert_many_validates_all_keys() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claims = [
        _make_claim(entity_key="person:alice", id="cl-ok"),
        _make_claim(entity_key="bad:key", id="cl-bad"),
    ]
    import pytest

    with pytest.raises(ValueError, match="must start with one of"):
        store.insert_many(claims)


def test_insert_many_strips_whitespace() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claims = [
        _make_claim(entity_key="  person:alice  ", id="cl-1"),
        _make_claim(entity_key="  user.x.y  ", id="cl-2"),
    ]
    count = store.insert_many(claims)
    assert count == 2
    assert store.get_by_id("cl-1").entity_key == "person:alice"
    assert store.get_by_id("cl-2").entity_key == "user.x.y"


# ---------------------------------------------------------------------------
# content normalization
# ---------------------------------------------------------------------------


def test_insert_strips_content_whitespace() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(content="  hello world  ", id="cl-strip")
    store.insert(claim)
    result = store.get_by_id("cl-strip")
    assert result is not None
    assert result.content == "hello world"


def test_insert_collapses_internal_whitespace() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(content="hello   world\t\tfoo", id="cl-collapse")
    store.insert(claim)
    result = store.get_by_id("cl-collapse")
    assert result is not None
    assert result.content == "hello world foo"


def test_insert_collapses_newlines() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(content="line1\n\nline2\n\n\nline3", id="cl-newlines")
    store.insert(claim)
    result = store.get_by_id("cl-newlines")
    assert result is not None
    assert result.content == "line1 line2 line3"


def test_insert_many_normalizes_content() -> None:
    session = _make_session()
    store = ClaimStore(session)
    claims = [
        _make_claim(content="  hello  ", id="cl-1"),
        _make_claim(content="world\t\tfoo", id="cl-2"),
    ]
    count = store.insert_many(claims)
    assert count == 2
    assert store.get_by_id("cl-1").content == "hello"
    assert store.get_by_id("cl-2").content == "world foo"


def test_find_orphan_claims_returns_orphans() -> None:
    """Claims with person:* entity_key but no matching person row should be found."""
    session = _make_session()
    store = ClaimStore(session)
    # Create one person and two claims: one linked, one orphan
    session.add(
        PersonORM(id="person:alice", display_name="Alice", created_at="2026-01-01T00:00:00Z")
    )
    session.add(
        ClaimORM(
            id="claim-linked",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice exists",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.add(
        ClaimORM(
            id="claim-orphan",
            claim_type="fact",
            entity_key="person:nonexistent",
            content="Ghost claim",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    orphans = store.find_orphan_claims()
    assert len(orphans) == 1
    assert orphans[0]["claim_id"] == "claim-orphan"
    assert orphans[0]["entity_key"] == "person:nonexistent"


def test_find_orphan_claims_ignores_non_person_namespace() -> None:
    """Claims with user. or topic: entity_key should not be checked."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-user",
            claim_type="fact",
            entity_key="user.default",
            content="User claim",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.add(
        ClaimORM(
            id="claim-topic",
            claim_type="fact",
            entity_key="topic:ai",
            content="Topic claim",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    orphans = store.find_orphan_claims()
    assert len(orphans) == 0


def test_find_orphan_claims_ignores_non_active() -> None:
    """Non-active claims should not be reported as orphans."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-flagged",
            claim_type="fact",
            entity_key="person:ghost",
            content="Flagged claim",
            confidence=0.9,
            evidence_ids="[]",
            state="flagged",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    orphans = store.find_orphan_claims()
    assert len(orphans) == 0


def test_find_orphan_claims_empty_when_all_linked() -> None:
    """When all person:* claims have matching person rows, return empty."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        PersonORM(id="person:alice", display_name="Alice", created_at="2026-01-01T00:00:00Z")
    )
    session.add(
        ClaimORM(
            id="claim-ok",
            claim_type="fact",
            entity_key="person:alice",
            content="Good claim",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    orphans = store.find_orphan_claims()
    assert len(orphans) == 0


def test_find_fuzzy_duplicate_matches_similar() -> None:
    """Claims with similar content should be detected as fuzzy duplicates."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-existing",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice likes coffee",
            confidence=0.9,
            evidence_ids='["ev-1"]',
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    new_claim = _make_claim(
        content="Alice enjoys coffee",
        entity_key="person:alice",
        claim_type="fact",
        id="claim-new",
    )
    result = store.find_fuzzy_duplicate(new_claim, threshold=0.5)
    assert result is not None
    assert result.id == "claim-existing"


def test_find_fuzzy_duplicate_ignores_different_entity_key() -> None:
    """Fuzzy dedup should only match within the same entity_key."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-alice",
            claim_type="fact",
            entity_key="person:alice",
            content="likes coffee",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    new_claim = _make_claim(
        content="likes coffee",
        entity_key="person:bob",
        claim_type="fact",
        id="claim-bob",
    )
    result = store.find_fuzzy_duplicate(new_claim, threshold=0.5)
    assert result is None


def test_find_fuzzy_duplicate_ignores_different_claim_type() -> None:
    """Fuzzy dedup should only match within the same claim_type."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-fact",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice likes coffee",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    new_claim = _make_claim(
        content="Alice likes coffee",
        entity_key="person:alice",
        claim_type="preference",
        id="claim-pref",
    )
    result = store.find_fuzzy_duplicate(new_claim, threshold=0.5)
    assert result is None


def test_find_fuzzy_duplicate_no_match_below_threshold() -> None:
    """Claims with low similarity should not match."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-existing",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice likes coffee in the morning",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    new_claim = _make_claim(
        content="Bob enjoys tea at night",
        entity_key="person:alice",
        claim_type="fact",
        id="claim-new",
    )
    result = store.find_fuzzy_duplicate(new_claim, threshold=0.8)
    assert result is None


def test_fix_orphan_persons_creates_person_rows() -> None:
    """fix_orphan_persons should create person rows for orphan claims."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-orphan",
            claim_type="fact",
            entity_key="person:ghost",
            content="Orphan",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    fixes = store.fix_orphan_persons(dry_run=False)
    assert len(fixes) == 1
    assert fixes[0]["entity_key"] == "person:ghost"
    assert fixes[0]["display_name"] == "ghost"
    # Verify person row was created
    person = session.get(PersonORM, "person:ghost")
    assert person is not None
    assert person.display_name == "ghost"


def test_fix_orphan_persons_dry_run() -> None:
    """fix_orphan_persons with dry_run should not create person rows."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-orphan",
            claim_type="fact",
            entity_key="person:ghost",
            content="Orphan",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    fixes = store.fix_orphan_persons(dry_run=True)
    assert len(fixes) == 1
    # Verify person row was NOT created
    person = session.get(PersonORM, "person:ghost")
    assert person is None


def test_fix_orphan_persons_deduplicates_keys() -> None:
    """fix_orphan_persons should not create duplicate person rows."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-1",
            claim_type="fact",
            entity_key="person:ghost",
            content="First",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.add(
        ClaimORM(
            id="claim-2",
            claim_type="preference",
            entity_key="person:ghost",
            content="Second",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    fixes = store.fix_orphan_persons(dry_run=False)
    assert len(fixes) == 1


def test_claim_stats_returns_expected_keys() -> None:
    """claim_stats should return all expected keys."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-1",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    stats = store.claim_stats()
    assert "total" in stats
    assert "by_state" in stats
    assert "by_namespace" in stats
    assert "by_claim_type" in stats
    assert "top_entity_keys" in stats
    assert stats["total"] == 1
    assert stats["by_state"]["active"] == 1
    assert stats["by_claim_type"]["fact"] == 1


def test_claim_stats_empty_table() -> None:
    """claim_stats on empty table should return zeros."""
    session = _make_session()
    store = ClaimStore(session)
    stats = store.claim_stats()
    assert stats["total"] == 0
    assert stats["by_state"] == {}
    assert stats["top_entity_keys"] == []


def test_search_claims_finds_by_content() -> None:
    """search_claims should find claims matching content keyword."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-1",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice likes coffee",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.add(
        ClaimORM(
            id="claim-2",
            claim_type="fact",
            entity_key="person:bob",
            content="Bob likes tea",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    results = store.search_claims("coffee")
    assert len(results) == 1
    assert results[0].id == "claim-1"


def test_search_claims_with_filters() -> None:
    """search_claims should support entity_key and claim_type filters."""
    session = _make_session()
    store = ClaimStore(session)
    session.add(
        ClaimORM(
            id="claim-1",
            claim_type="fact",
            entity_key="person:alice",
            content="Alice likes coffee",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.add(
        ClaimORM(
            id="claim-2",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice likes tea",
            confidence=0.9,
            evidence_ids="[]",
            state="active",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    session.commit()
    results = store.search_claims("likes", entity_key="person:alice", claim_type="fact")
    assert len(results) == 1
    assert results[0].id == "claim-1"


def test_search_claims_no_match() -> None:
    """search_claims should return empty list when no match."""
    session = _make_session()
    store = ClaimStore(session)
    results = store.search_claims("nonexistent")
    assert results == []


# ---------------------------------------------------------------------------
# FTS5 search tests (migration 10 path)
# ---------------------------------------------------------------------------


def _make_session_with_fts():
    """Create a session with FTS5 virtual table and triggers (migration 10 logic)."""
    from sqlalchemy import text as sa_text

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(sa_text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS claims_fts "
            "USING fts5(content, entity_key, content=claim, content_rowid=rowid, tokenize=unicode61)"
        ))
        conn.execute(sa_text(
            "INSERT INTO claims_fts(claims_fts) VALUES('rebuild')"
        ))
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS claims_fts_ai AFTER INSERT ON claim
            WHEN NEW.state = 'active'
            BEGIN
              INSERT INTO claims_fts(rowid, content, entity_key)
              VALUES (NEW.rowid, NEW.content, NEW.entity_key);
            END
        """))
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS claims_fts_ad AFTER DELETE ON claim
            BEGIN
              INSERT INTO claims_fts(claims_fts, rowid, content, entity_key)
              VALUES('delete', OLD.rowid, OLD.content, OLD.entity_key);
            END
        """))
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS claims_fts_au
            AFTER UPDATE OF content, entity_key, state ON claim
            BEGIN
              INSERT INTO claims_fts(claims_fts, rowid, content, entity_key)
              VALUES('delete', OLD.rowid, OLD.content, OLD.entity_key);
              INSERT INTO claims_fts(rowid, content, entity_key)
              SELECT NEW.rowid, NEW.content, NEW.entity_key WHERE NEW.state = 'active';
            END
        """))
    return sessionmaker(bind=engine, future=True)()


def test_search_claims_fts5_english_term() -> None:
    """FTS5 MATCH should find claims by English keyword."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee", "entity_key": "person:alice"},
        {"id": "cl-2", "content": "Bob likes tea", "entity_key": "person:bob"},
    ])
    results = store.search_claims("coffee")
    assert len(results) == 1
    assert results[0].id == "cl-1"


def test_search_claims_fts5_with_entity_key_filter() -> None:
    """FTS5 search should respect entity_key filter."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee", "entity_key": "person:alice"},
        {"id": "cl-2", "content": "Bob likes coffee too", "entity_key": "person:bob"},
    ])
    results = store.search_claims("coffee", entity_key="person:alice")
    assert len(results) == 1
    assert results[0].id == "cl-1"


def test_search_claims_fts5_with_claim_type_filter() -> None:
    """FTS5 search should respect claim_type filter."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "likes coffee", "claim_type": "preference"},
        {"id": "cl-2", "content": "drinks coffee daily", "claim_type": "habit"},
    ])
    results = store.search_claims("coffee", claim_type="preference")
    assert len(results) == 1
    assert results[0].id == "cl-1"


def test_search_claims_fts5_no_match() -> None:
    """FTS5 MATCH should return empty when no match."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee"},
    ])
    results = store.search_claims("nonexistent")
    assert results == []


def test_search_claims_fts5_empty_query() -> None:
    """Empty query should return empty list."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee"},
    ])
    results = store.search_claims("  ")
    assert results == []


def test_search_claims_fts5_triggers_insert() -> None:
    """FTS5 triggers should auto-index new claims on insert."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    claim = Claim(
        id="cl-new",
        claim_type="fact",
        entity_key="person:alice",
        content="Alice enjoys espresso",
        confidence=0.9,
        evidence_ids=["ev-001"],
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
    )
    store.insert(claim)
    results = store.search_claims("espresso")
    assert len(results) == 1
    assert results[0].id == "cl-new"


def test_search_claims_fts5_update_trigger() -> None:
    """FTS5 update trigger should re-index when content changes."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee"},
    ])
    # Verify initial search works
    assert len(store.search_claims("coffee")) == 1

    # Update content via ORM
    row = session.get(ClaimORM, "cl-1")
    row.content = "Alice prefers tea"
    session.commit()

    # Old content should not match, new content should
    assert len(store.search_claims("coffee")) == 0
    assert len(store.search_claims("tea")) == 1


def test_search_claims_fts5_delete_trigger() -> None:
    """FTS5 delete trigger should remove claims from index on delete."""
    session = _make_session_with_fts()
    store = ClaimStore(session)
    _seed_claims(session, [
        {"id": "cl-1", "content": "Alice likes coffee"},
    ])
    assert len(store.search_claims("coffee")) == 1

    # Delete the claim
    session.delete(session.get(ClaimORM, "cl-1"))
    session.commit()

    assert len(store.search_claims("coffee")) == 0


# ---------------------------------------------------------------------------
# merge_reinforce (extraction duplicate path)
# ---------------------------------------------------------------------------


def test_merge_reinforce_merges_evidence_ids() -> None:
    """merge_reinforce should merge evidence_ids from new claim into existing."""
    session = _make_session()
    store = ClaimStore(session)

    # Create existing claim with some evidence_ids
    existing = ClaimORM(
        id="claim-existing",
        claim_type="preference",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids='["ev-001", "ev-002"]',
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
        metadata_json="{}",
    )
    session.add(existing)
    session.commit()

    # Create new claim with different evidence_ids
    new_claim = _make_claim(
        id="claim-new",
        entity_key="person:alice",
        content="Alice likes coffee",
        evidence_ids=["ev-002", "ev-003", "ev-004"],
    )

    store.merge_reinforce(existing, new_claim)

    # Verify evidence_ids were merged and deduplicated
    updated = store.get_by_id("claim-existing")
    assert updated.evidence_ids_list() == ["ev-001", "ev-002", "ev-003", "ev-004"]


def test_merge_reinforce_no_change_when_same_evidence_ids() -> None:
    """merge_reinforce should not modify when evidence_ids are identical."""
    session = _make_session()
    store = ClaimStore(session)

    existing = ClaimORM(
        id="claim-existing",
        claim_type="preference",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids='["ev-001"]',
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
        metadata_json="{}",
    )
    session.add(existing)
    session.commit()

    # New claim with same evidence_ids
    new_claim = _make_claim(
        id="claim-new",
        entity_key="person:alice",
        content="Alice likes coffee",
        evidence_ids=["ev-001"],
    )

    store.merge_reinforce(existing, new_claim)

    # Should not change
    updated = store.get_by_id("claim-existing")
    assert updated.evidence_ids_list() == ["ev-001"]


def test_merge_reinforce_preserves_existing_claim_fields() -> None:
    """merge_reinforce should not modify other fields of existing claim."""
    session = _make_session()
    store = ClaimStore(session)

    existing = ClaimORM(
        id="claim-existing",
        claim_type="preference",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids='["ev-001"]',
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="long_term",
        metadata_json='{"source": "extraction"}',
    )
    session.add(existing)
    session.commit()

    new_claim = _make_claim(
        id="claim-new",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.7,
        evidence_ids=["ev-002"],
        memory_level="working",
    )

    store.merge_reinforce(existing, new_claim)

    updated = store.get_by_id("claim-existing")
    # Original fields should be preserved
    assert updated.confidence == 0.9
    assert updated.memory_level == "long_term"
    assert updated.state == "active"
    # Only evidence_ids should be merged
    assert updated.evidence_ids_list() == ["ev-001", "ev-002"]


def test_merge_reinforce_handles_empty_existing_evidence_ids() -> None:
    """merge_reinforce should handle existing claim with empty evidence_ids."""
    session = _make_session()
    store = ClaimStore(session)

    existing = ClaimORM(
        id="claim-existing",
        claim_type="preference",
        entity_key="person:alice",
        content="Alice likes coffee",
        confidence=0.9,
        evidence_ids='[]',
        state="active",
        created_at="2026-01-01T00:00:00Z",
        memory_level="working",
        metadata_json="{}",
    )
    session.add(existing)
    session.commit()

    new_claim = _make_claim(
        id="claim-new",
        entity_key="person:alice",
        content="Alice likes coffee",
        evidence_ids=["ev-001", "ev-002"],
    )

    store.merge_reinforce(existing, new_claim)

    updated = store.get_by_id("claim-existing")
    assert updated.evidence_ids_list() == ["ev-001", "ev-002"]


def test_duplicate_extraction_does_not_crash() -> None:
    """Simulate duplicate extraction path: find duplicate -> merge_reinforce."""
    session = _make_session()
    store = ClaimStore(session)

    # Insert initial claim
    initial_claim = _make_claim(
        id="claim-1",
        entity_key="person:alice",
        content="Alice likes coffee",
        evidence_ids=["ev-001"],
    )
    store.insert(initial_claim)

    # Simulate duplicate extraction: same content, different evidence
    duplicate_claim = _make_claim(
        id="claim-2",
        entity_key="person:alice",
        content="Alice likes coffee",
        evidence_ids=["ev-002", "ev-003"],
    )

    # Find exact duplicate
    existing = store.find_exact_active_duplicate(duplicate_claim)
    assert existing is not None
    assert existing.id == "claim-1"

    # Merge (this is what extraction.py does)
    store.merge_reinforce(existing, duplicate_claim)

    # Verify merge worked
    updated = store.get_by_id("claim-1")
    assert updated.evidence_ids_list() == ["ev-001", "ev-002", "ev-003"]

    # Verify no new claim was created
    assert store.get_by_id("claim-2") is None


# ---------------------------------------------------------------------------
# Temporal versioning (valid_from / valid_to)
# ---------------------------------------------------------------------------


def test_insert_sets_valid_from_to_created_at() -> None:
    """Inserting a claim should set valid_from equal to created_at."""
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(
        id="cl-temporal-001",
        created_at="2026-06-01T10:00:00Z",
    )
    store.insert(claim)
    row = store.get_by_id("cl-temporal-001")
    assert row is not None
    assert row.valid_from == "2026-06-01T10:00:00Z"
    assert row.valid_to is None


def test_supersede_sets_valid_to() -> None:
    """Superseding a claim should set valid_to to current UTC time."""
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(
        id="cl-old-001",
        created_at="2026-01-01T00:00:00Z",
    )
    store.insert(claim)

    store.update_state("cl-old-001", "superseded", superseded_by="cl-new-001")

    row = store.get_by_id("cl-old-001")
    assert row is not None
    assert row.state == "superseded"
    assert row.superseded_by == "cl-new-001"
    # valid_to should be set to a timestamp
    assert row.valid_to is not None
    # The valid_to timestamp should be around now (within a few seconds)
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    valid_to_dt = datetime.fromisoformat(row.valid_to.replace("Z", "+00:00"))
    delta = abs((now - valid_to_dt).total_seconds())
    assert delta < 10, f"valid_to should be near now, delta={delta}s"


def test_non_supersede_does_not_set_valid_to() -> None:
    """Changing state to non-superseded should not set valid_to."""
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(
        id="cl-flag-001",
        created_at="2026-01-01T00:00:00Z",
    )
    store.insert(claim)

    store.update_state("cl-flag-001", "flagged")

    row = store.get_by_id("cl-flag-001")
    assert row is not None
    assert row.state == "flagged"
    assert row.valid_to is None


def test_superseded_claim_has_valid_from_and_valid_to() -> None:
    """A superseded claim should have both valid_from (insert time) and valid_to (supersede time)."""
    session = _make_session()
    store = ClaimStore(session)
    claim = _make_claim(
        id="cl-lifecycle-001",
        created_at="2026-03-15T08:00:00Z",
    )
    store.insert(claim)
    store.update_state("cl-lifecycle-001", "superseded", superseded_by="cl-lifecycle-002")

    row = store.get_by_id("cl-lifecycle-001")
    assert row is not None
    assert row.valid_from == "2026-03-15T08:00:00Z"
    assert row.valid_to is not None
    assert row.valid_from != row.valid_to


def test_new_claims_after_supersede_have_valid_to_none() -> None:
    """New claims inserted after superseding should have valid_to=None."""
    session = _make_session()
    store = ClaimStore(session)

    # Insert and supersede old claim
    old_claim = _make_claim(
        id="cl-old",
        created_at="2026-01-01T00:00:00Z",
    )
    store.insert(old_claim)
    store.update_state("cl-old", "superseded", superseded_by="cl-new")

    # Insert new claim
    new_claim = _make_claim(
        id="cl-new",
        created_at="2026-06-01T00:00:00Z",
    )
    store.insert(new_claim)

    old_row = store.get_by_id("cl-old")
    new_row = store.get_by_id("cl-new")

    assert old_row.valid_to is not None  # superseded has valid_to
    assert new_row.valid_to is None  # fresh claim has no valid_to
    assert new_row.valid_from == "2026-06-01T00:00:00Z"


def test_temporal_versioning_query_active_without_valid_to() -> None:
    """Active claims should have valid_to=None (currently valid)."""
    session = _make_session()
    store = ClaimStore(session)

    store.insert(
        _make_claim(id="cl-active-001", created_at="2026-01-01T00:00:00Z")
    )
    store.insert(
        _make_claim(id="cl-active-002", created_at="2026-06-01T00:00:00Z")
    )
    # Insert then supersede
    store.insert(
        _make_claim(id="cl-old-001", created_at="2026-01-01T00:00:00Z")
    )
    store.update_state("cl-old-001", "superseded", superseded_by="cl-active-002")

    active_claims = store.get_active_by_entity_key("person:alice")
    # Both active claims should have valid_to = None
    for row in active_claims:
        assert row.valid_to is None


def test_multiple_supersede_chain() -> None:
    """Each superseded claim in a chain should have its own valid_to timestamp."""
    session = _make_session()
    store = ClaimStore(session)

    store.insert(
        _make_claim(id="cl-v1", created_at="2026-01-01T00:00:00Z")
    )
    store.insert(
        _make_claim(id="cl-v2", created_at="2026-03-01T00:00:00Z")
    )
    store.insert(
        _make_claim(id="cl-v3", created_at="2026-06-01T00:00:00Z")
    )

    # v1 superseded by v2
    store.update_state("cl-v1", "superseded", superseded_by="cl-v2")
    # v2 superseded by v3
    store.update_state("cl-v2", "superseded", superseded_by="cl-v3")

    v1 = store.get_by_id("cl-v1")
    v2 = store.get_by_id("cl-v2")
    v3 = store.get_by_id("cl-v3")

    assert v1.state == "superseded"
    assert v1.superseded_by == "cl-v2"
    assert v1.valid_from == "2026-01-01T00:00:00Z"
    assert v1.valid_to is not None

    assert v2.state == "superseded"
    assert v2.superseded_by == "cl-v3"
    assert v2.valid_from == "2026-03-01T00:00:00Z"
    assert v2.valid_to is not None

    assert v3.state == "active"
    assert v3.superseded_by is None
    assert v3.valid_from == "2026-06-01T00:00:00Z"
    assert v3.valid_to is None
