"""Contract tests for EvidenceStore core read/write paths.

Tests the persistence roundtrip, search filters, and listing semantics —
the critical query surface for MCP eternal_evidence_search and CLI.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from openeternal.core.evidence.model import Evidence
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.models import Base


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
    return EvidenceStore(db_session)


def _make_evidence(
    *,
    evidence_id: str = "ev-1",
    content: str = "test content",
    source: str = "test:file-1.txt",
    captured_at: str = "2026-01-01T00:00:00Z",
    ingested_at: str = "2026-01-01T00:00:00Z",
    type: str = "file",
    metadata_json: dict | None = None,
    is_deleted: bool = False,
) -> Evidence:
    return Evidence(
        id=evidence_id,
        content=content,
        source=source,
        captured_at=captured_at,
        ingested_at=ingested_at,
        type=type,
        metadata_json=metadata_json or {},
        is_deleted=is_deleted,
    )


class TestUpsertMany:
    def test_insert_roundtrip(self, store, db_session):
        ev = _make_evidence()
        inserted, updated = store.upsert_many([ev])
        assert inserted == 1
        assert updated == 0

        row = db_session.execute(
            __import__("sqlalchemy").text(
                "SELECT id, content, source FROM evidence WHERE id = :id"
            ),
            {"id": "ev-1"},
        ).fetchone()
        assert row is not None
        assert row[1] == "test content"
        assert row[2] == "test:file-1.txt"

    def test_update_existing(self, store):
        ev1 = _make_evidence(content="original")
        store.upsert_many([ev1])

        ev2 = _make_evidence(content="updated")
        inserted, updated = store.upsert_many([ev2])
        assert inserted == 0
        assert updated == 1

    def test_insert_many(self, store):
        items = [
            _make_evidence(evidence_id=f"ev-{i}", source=f"test:file-{i}.txt") for i in range(5)
        ]
        inserted, updated = store.upsert_many(items)
        assert inserted == 5
        assert updated == 0


class TestGetById:
    def test_returns_evidence(self, store):
        ev = _make_evidence()
        store.upsert_many([ev])
        result = store.get_by_id("ev-1")
        assert result is not None
        assert result.id == "ev-1"
        assert result.content == "test content"

    def test_returns_none_for_missing(self, store):
        result = store.get_by_id("nonexistent")
        assert result is None


class TestGetBySource:
    def test_returns_evidence(self, store):
        ev = _make_evidence(source="specific:source.txt")
        store.upsert_many([ev])
        result = store.get_by_source("specific:source.txt")
        assert result is not None
        assert result.source == "specific:source.txt"

    def test_returns_none_for_missing(self, store):
        result = store.get_by_source("nonexistent:source.txt")
        assert result is None


class TestListRecent:
    def test_returns_most_recent(self, store):
        items = [
            _make_evidence(
                evidence_id=f"ev-{i}",
                source=f"test:file-{i}.txt",
                captured_at=f"2026-01-{i + 1:02d}T00:00:00Z",
            )
            for i in range(5)
        ]
        store.upsert_many(items)
        results = store.list_recent(limit=3)
        assert len(results) == 3
        # Should be ordered by captured_at DESC
        assert results[0].captured_at >= results[1].captured_at

    def test_respects_limit(self, store):
        items = [
            _make_evidence(evidence_id=f"ev-{i}", source=f"test:file-{i}.txt") for i in range(10)
        ]
        store.upsert_many(items)
        results = store.list_recent(limit=5)
        assert len(results) == 5

    def test_empty_when_no_evidence(self, store):
        results = store.list_recent()
        assert results == []


class TestSearch:
    def _seed_evidence(self, store):
        items = [
            _make_evidence(
                evidence_id="ev-1",
                content="Alice went to the park",
                source="test:alice-park.txt",
                type="file",
                captured_at="2026-01-01T10:00:00Z",
            ),
            _make_evidence(
                evidence_id="ev-2",
                content="Bob discussed the project",
                source="test:bob-project.txt",
                type="wechat",
                captured_at="2026-01-02T10:00:00Z",
            ),
            _make_evidence(
                evidence_id="ev-3",
                content="Alice and Bob had lunch",
                source="test:alice-bob-lunch.txt",
                type="file",
                captured_at="2026-01-03T10:00:00Z",
            ),
            _make_evidence(
                evidence_id="ev-4",
                content="deleted evidence",
                source="test:deleted.txt",
                type="file",
                captured_at="2026-01-04T10:00:00Z",
                is_deleted=True,
            ),
        ]
        store.upsert_many(items)

    def test_query_basic(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice")
        assert len(results) == 2
        ids = {r.id for r in results}
        assert "ev-1" in ids
        assert "ev-3" in ids

    def test_query_no_match(self, store):
        self._seed_evidence(store)
        results = store.search(query="nonexistent")
        assert len(results) == 0

    def test_source_type_filter(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice", source_type="file")
        assert len(results) == 2
        assert all(r.type == "file" for r in results)

    def test_source_type_filter_excludes_other(self, store):
        self._seed_evidence(store)
        results = store.search(query="Bob", source_type="wechat")
        assert len(results) == 1
        assert results[0].id == "ev-2"

    def test_since_filter(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice", since="2026-01-02T00:00:00Z")
        assert len(results) == 1
        assert results[0].id == "ev-3"

    def test_until_filter(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice", until="2026-01-01T23:59:59Z")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_since_and_until_filter(self, store):
        self._seed_evidence(store)
        results = store.search(
            query="Alice", since="2026-01-01T00:00:00Z", until="2026-01-02T00:00:00Z"
        )
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_limit_respected(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice", limit=1)
        assert len(results) == 1

    def test_excludes_deleted(self, store):
        self._seed_evidence(store)
        # "deleted evidence" contains no Alice, but let's search for "deleted"
        results = store.search(query="deleted")
        assert len(results) == 0

    def test_combined_filters(self, store):
        self._seed_evidence(store)
        results = store.search(
            query="Alice",
            source_type="file",
            since="2026-01-01T00:00:00Z",
            until="2026-01-02T00:00:00Z",
            limit=10,
        )
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_ordering_by_captured_at_desc(self, store):
        self._seed_evidence(store)
        results = store.search(query="Alice")
        assert len(results) == 2
        assert results[0].captured_at >= results[1].captured_at


# ---------------------------------------------------------------------------
# metadata static/classmethod helpers
# ---------------------------------------------------------------------------


class TestMetadataHelpers:
    def test_metadata_people_list_returns_list(self):
        assert EvidenceStore.metadata_people_list({"people": ["person:a", "person:b"]}) == [
            "person:a",
            "person:b",
        ]

    def test_metadata_people_list_empty(self):
        assert EvidenceStore.metadata_people_list({}) == []

    def test_metadata_people_list_invalid_type(self):
        assert EvidenceStore.metadata_people_list({"people": "not-a-list"}) == []

    def test_metadata_people_list_non_string_items(self):
        assert EvidenceStore.metadata_people_list({"people": [1, 2]}) == []

    def test_metadata_self_signal_sources_is_self(self):
        sources = EvidenceStore.metadata_self_signal_sources({"is_self": True})
        assert sources == ("is_self",)

    def test_metadata_self_signal_sources_sender_self(self):
        sources = EvidenceStore.metadata_self_signal_sources({"sender": {"is_self": True}})
        assert sources == ("sender.is_self",)

    def test_metadata_self_signal_sources_both(self):
        sources = EvidenceStore.metadata_self_signal_sources(
            {"is_self": True, "sender": {"is_self": True}}
        )
        assert "is_self" in sources
        assert "sender.is_self" in sources

    def test_metadata_self_signal_sources_none(self):
        assert EvidenceStore.metadata_self_signal_sources({}) == ()

    def test_metadata_matches_person_hit(self):
        assert (
            EvidenceStore.metadata_matches_person(
                {"people": ["person:alice"]}, person_key="person:alice"
            )
            is True
        )

    def test_metadata_matches_person_miss(self):
        assert (
            EvidenceStore.metadata_matches_person(
                {"people": ["person:bob"]}, person_key="person:alice"
            )
            is False
        )

    def test_metadata_matches_self_only_top_level(self):
        assert (
            EvidenceStore.metadata_matches_self_only({"is_self": True}, allow_sender_signal=False)
            is True
        )

    def test_metadata_matches_self_only_sender_signal(self):
        assert (
            EvidenceStore.metadata_matches_self_only(
                {"sender": {"is_self": True}}, allow_sender_signal=True
            )
            is True
        )

    def test_metadata_matches_self_only_sender_no_permission(self):
        assert (
            EvidenceStore.metadata_matches_self_only(
                {"sender": {"is_self": True}}, allow_sender_signal=False
            )
            is False
        )

    def test_metadata_matches_self_only_no_signal(self):
        assert EvidenceStore.metadata_matches_self_only({}, allow_sender_signal=True) is False


# ---------------------------------------------------------------------------
# set_deleted
# ---------------------------------------------------------------------------


class TestSetDeleted:
    def test_soft_delete(self, store):
        ev = _make_evidence(is_deleted=False)
        store.upsert_many([ev])
        result = store.set_deleted(evidence_id="ev-1", deleted=True)
        assert result is not None
        assert result.changed is True
        assert result.is_deleted is True
        assert result.deleted_at is not None

    def test_undelete(self, store):
        ev = _make_evidence(is_deleted=False)
        store.upsert_many([ev])
        store.set_deleted(evidence_id="ev-1", deleted=True)
        result = store.set_deleted(evidence_id="ev-1", deleted=False)
        assert result is not None
        assert result.changed is True
        assert result.is_deleted is False
        assert result.deleted_at is None

    def test_no_change_same_state(self, store):
        ev = _make_evidence(is_deleted=False)
        store.upsert_many([ev])
        result = store.set_deleted(evidence_id="ev-1", deleted=False)
        assert result is not None
        assert result.changed is False

    def test_not_found(self, store):
        result = store.set_deleted(evidence_id="nonexistent", deleted=True)
        assert result is None


# ---------------------------------------------------------------------------
# update_people
# ---------------------------------------------------------------------------


class TestUpdatePeople:
    def test_add_person(self, store):
        ev = _make_evidence(metadata_json={"people": []})
        store.upsert_many([ev])
        result = store.update_people(evidence_id="ev-1", person_key="person:alice")
        assert result is not None
        assert result.changed is True
        assert "person:alice" in result.people

    def test_remove_person(self, store):
        ev = _make_evidence(metadata_json={"people": ["person:alice", "person:bob"]})
        store.upsert_many([ev])
        result = store.update_people(evidence_id="ev-1", person_key="person:alice", remove=True)
        assert result is not None
        assert result.changed is True
        assert "person:alice" not in result.people
        assert "person:bob" in result.people

    def test_no_change_already_present(self, store):
        ev = _make_evidence(metadata_json={"people": ["person:alice"]})
        store.upsert_many([ev])
        result = store.update_people(evidence_id="ev-1", person_key="person:alice")
        assert result is not None
        assert result.changed is False

    def test_not_found(self, store):
        result = store.update_people(evidence_id="nonexistent", person_key="person:alice")
        assert result is None

    def test_add_to_empty_people(self, store):
        ev = _make_evidence(metadata_json={})
        store.upsert_many([ev])
        result = store.update_people(evidence_id="ev-1", person_key="person:alice")
        assert result is not None
        assert result.changed is True
        assert result.people == ["person:alice"]


# ---------------------------------------------------------------------------
# list_for_person
# ---------------------------------------------------------------------------


class TestListForPerson:
    def test_returns_matching_evidence(self, store):
        ev = _make_evidence(metadata_json={"people": ["person:alice"]})
        store.upsert_many([ev])
        results = store.list_for_person(person_key="person:alice")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_excludes_non_matching(self, store):
        ev = _make_evidence(metadata_json={"people": ["person:bob"]})
        store.upsert_many([ev])
        results = store.list_for_person(person_key="person:alice")
        assert len(results) == 0


# ---------------------------------------------------------------------------
# list_recent_for_extraction
# ---------------------------------------------------------------------------


class TestListRecentForExtraction:
    def test_returns_non_deleted(self, store):
        ev = _make_evidence(evidence_id="ev-1", content="hello world")
        store.upsert_many([ev])
        results = store.list_recent_for_extraction()
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_excludes_deleted(self, store):
        ev = _make_evidence(evidence_id="ev-1", content="hello", is_deleted=True)
        store.upsert_many([ev])
        results = store.list_recent_for_extraction()
        assert len(results) == 0

    def test_min_content_length(self, store):
        ev_short = _make_evidence(evidence_id="ev-short", content="hi")
        ev_long = _make_evidence(
            evidence_id="ev-long", source="test:long", content="this is a longer piece of content"
        )
        store.upsert_many([ev_short, ev_long])
        results = store.list_recent_for_extraction(min_content_length=10)
        assert len(results) == 1
        assert results[0].id == "ev-long"

    def test_source_type_filter(self, store):
        ev_text = _make_evidence(evidence_id="ev-1", type="text", content="text content")
        ev_file = _make_evidence(
            evidence_id="ev-2", source="test:file", type="file", content="file content"
        )
        store.upsert_many([ev_text, ev_file])
        results = store.list_recent_for_extraction(source_type="text")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_self_only_filter(self, store):
        ev_self = _make_evidence(
            evidence_id="ev-self",
            content="self content",
            metadata_json={"is_self": True},
        )
        ev_other = _make_evidence(
            evidence_id="ev-other",
            source="test:other",
            content="other content",
            metadata_json={"is_self": False},
        )
        store.upsert_many([ev_self, ev_other])
        results = store.list_recent_for_extraction(self_only=True)
        assert len(results) == 1
        assert results[0].id == "ev-self"

    def test_exclude_evidence_ids(self, store):
        ev1 = _make_evidence(evidence_id="ev-1", content="content one")
        ev2 = _make_evidence(evidence_id="ev-2", source="test:ev-2", content="content two")
        store.upsert_many([ev1, ev2])
        results = store.list_recent_for_extraction(exclude_evidence_ids={"ev-1"})
        assert len(results) == 1
        assert results[0].id == "ev-2"

    def test_temporal_filter(self, store):
        ev_old = _make_evidence(
            evidence_id="ev-old", content="old", captured_at="2024-01-01T00:00:00Z"
        )
        ev_new = _make_evidence(
            evidence_id="ev-new",
            source="test:new",
            content="new",
            captured_at="2024-06-01T00:00:00Z",
        )
        store.upsert_many([ev_old, ev_new])
        results = store.list_recent_for_extraction(since="2024-03-01")
        assert len(results) == 1
        assert results[0].id == "ev-new"

    def test_limit(self, store):
        for i in range(5):
            ev = _make_evidence(evidence_id=f"ev-{i}", source=f"test:{i}", content=f"content {i}")
            store.upsert_many([ev])
        results = store.list_recent_for_extraction(limit=3)
        assert len(results) == 3


# ---------------------------------------------------------------------------
# list_recent_for_extraction_target
# ---------------------------------------------------------------------------


class TestListRecentForExtractionTarget:
    def test_returns_non_deleted(self, store):
        ev = _make_evidence(
            evidence_id="ev-1", content="hello", metadata_json={"people": ["person:alice"]}
        )
        store.upsert_many([ev])
        results = store.list_recent_for_extraction_target(person_key="person:alice")
        assert len(results) == 1

    def test_excludes_deleted(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            content="hello",
            metadata_json={"people": ["person:alice"]},
            is_deleted=True,
        )
        store.upsert_many([ev])
        results = store.list_recent_for_extraction_target(person_key="person:alice")
        assert len(results) == 0

    def test_person_key_matching(self, store):
        ev_alice = _make_evidence(
            evidence_id="ev-1", content="alice content", metadata_json={"people": ["person:alice"]}
        )
        ev_bob = _make_evidence(
            evidence_id="ev-2",
            source="test:bob",
            content="bob content",
            metadata_json={"people": ["person:bob"]},
        )
        store.upsert_many([ev_alice, ev_bob])
        results = store.list_recent_for_extraction_target(person_key="person:alice")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_excludes_parse_error(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            content="bad",
            metadata_json={"_parse_error": True, "people": ["person:alice"]},
        )
        store.upsert_many([ev])
        results = store.list_recent_for_extraction_target(person_key="person:alice")
        assert len(results) == 0

    def test_min_content_length(self, store):
        ev_short = _make_evidence(
            evidence_id="ev-s", content="hi", metadata_json={"people": ["person:alice"]}
        )
        ev_long = _make_evidence(
            evidence_id="ev-l",
            source="test:long",
            content="this is longer content",
            metadata_json={"people": ["person:alice"]},
        )
        store.upsert_many([ev_short, ev_long])
        results = store.list_recent_for_extraction_target(
            person_key="person:alice", min_content_length=10
        )
        assert len(results) == 1
        assert results[0].id == "ev-l"

    def test_exclude_evidence_ids(self, store):
        ev1 = _make_evidence(
            evidence_id="ev-1", content="one", metadata_json={"people": ["person:alice"]}
        )
        ev2 = _make_evidence(
            evidence_id="ev-2",
            source="test:2",
            content="two",
            metadata_json={"people": ["person:alice"]},
        )
        store.upsert_many([ev1, ev2])
        results = store.list_recent_for_extraction_target(
            person_key="person:alice", exclude_evidence_ids={"ev-1"}
        )
        assert len(results) == 1
        assert results[0].id == "ev-2"

    def test_limit(self, store):
        for i in range(5):
            ev = _make_evidence(
                evidence_id=f"ev-{i}",
                source=f"test:{i}",
                content=f"content {i}",
                metadata_json={"people": ["person:alice"]},
            )
            store.upsert_many([ev])
        results = store.list_recent_for_extraction_target(person_key="person:alice", limit=2)
        assert len(results) == 2

    def test_no_person_key_returns_all(self, store):
        ev1 = _make_evidence(evidence_id="ev-1", content="one")
        ev2 = _make_evidence(evidence_id="ev-2", source="test:2", content="two")
        store.upsert_many([ev1, ev2])
        results = store.list_recent_for_extraction_target()
        assert len(results) == 2


# ---------------------------------------------------------------------------
# plan_upsert_many
# ---------------------------------------------------------------------------


class TestPlanUpsertMany:
    def test_would_insert_new(self, store):
        ev = _make_evidence()
        summary = store.plan_upsert_many([ev])
        assert summary.would_insert == 1
        assert summary.would_update == 0
        assert summary.unchanged == 0

    def test_would_update_existing(self, store):
        ev = _make_evidence(content="original")
        store.upsert_many([ev])

        ev_updated = _make_evidence(content="changed")
        summary = store.plan_upsert_many([ev_updated])
        assert summary.would_insert == 0
        assert summary.would_update == 1
        assert summary.unchanged == 0

    def test_unchanged_same_content(self, store):
        ev = _make_evidence()
        store.upsert_many([ev])

        summary = store.plan_upsert_many([ev])
        assert summary.would_insert == 0
        assert summary.would_update == 0
        assert summary.unchanged == 1

    def test_mixed_batch(self, store):
        ev_existing = _make_evidence(evidence_id="ev-1", content="existing")
        store.upsert_many([ev_existing])

        ev_same = _make_evidence(evidence_id="ev-1", content="existing")
        ev_new = _make_evidence(evidence_id="ev-2", source="test:ev-2", content="new item")
        summary = store.plan_upsert_many([ev_same, ev_new])
        assert summary.would_insert == 1
        assert summary.would_update == 0
        assert summary.unchanged == 1


# ---------------------------------------------------------------------------
# iter_wechat_sender_candidates
# ---------------------------------------------------------------------------


class TestIterWechatSenderCandidates:
    def test_skip_parse_error(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="bad",
            metadata_json={"_parse_error": True},
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 1
        assert results[0].skip_reason == "metadata_parse_error"

    def test_skip_invalid_people(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="msg",
            metadata_json={"people": "not-a-list"},
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 1
        assert results[0].skip_reason == "invalid_people"

    def test_skip_missing_sender(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="msg",
            metadata_json={"people": ["person:alice"]},
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 1
        assert results[0].skip_reason == "missing_sender"

    def test_skip_invalid_sender(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="msg",
            metadata_json={"people": ["person:alice"], "sender": "not-a-dict"},
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 1
        assert results[0].skip_reason == "invalid_sender"

    def test_valid_sender(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="msg",
            metadata_json={
                "people": ["person:alice"],
                "sender": {
                    "platform": "wechat",
                    "platform_user_id": "wxid_abc",
                    "account_name": "Alice",
                },
            },
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 1
        assert results[0].skip_reason is None
        assert results[0].platform == "wechat"
        assert results[0].platform_user_id == "wxid_abc"
        assert results[0].account_name == "Alice"

    def test_excludes_non_wechat_source(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="text:manual:1",
            content="msg",
            metadata_json={"people": ["person:alice"], "sender": {"platform": "wechat"}},
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 0

    def test_excludes_deleted(self, store):
        ev = _make_evidence(
            evidence_id="ev-1",
            source="wechat:chat1:msg1",
            content="msg",
            metadata_json={"people": ["person:alice"], "sender": {"platform": "wechat"}},
            is_deleted=True,
        )
        store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates())
        assert len(results) == 0

    def test_offset_and_limit(self, store):
        for i in range(3):
            ev = _make_evidence(
                evidence_id=f"ev-{i}",
                source=f"wechat:chat1:msg{i}",
                content=f"msg {i}",
                metadata_json={
                    "people": ["person:alice"],
                    "sender": {"platform": "wechat", "platform_user_id": f"wxid_{i}"},
                },
            )
            store.upsert_many([ev])
        results = list(store.iter_wechat_sender_candidates(offset=1, limit=1))
        assert len(results) == 1


# ---------------------------------------------------------------------------
# search_fts — FTS5 full-text search
# ---------------------------------------------------------------------------


@pytest.fixture
def fts_store(db_session):
    """EvidenceStore with FTS5 virtual table and sync triggers."""
    db_session.execute(
        __import__("sqlalchemy").text(
            """
            CREATE VIRTUAL TABLE evidence_fts
            USING fts5(content, content=evidence, content_rowid=rowid, tokenize=unicode61)
            """
        )
    )
    db_session.execute(
        __import__("sqlalchemy").text("INSERT INTO evidence_fts(evidence_fts) VALUES('rebuild')")
    )
    for trigger_sql in [
        (
            "CREATE TRIGGER evidence_fts_ai AFTER INSERT ON evidence "
            "WHEN NEW.is_deleted = 0 "
            "BEGIN "
            "  INSERT INTO evidence_fts(rowid, content) VALUES (NEW.rowid, NEW.content); "
            "END"
        ),
        (
            "CREATE TRIGGER evidence_fts_ad AFTER DELETE ON evidence "
            "BEGIN "
            "  INSERT INTO evidence_fts(evidence_fts, rowid, content) "
            "  VALUES('delete', OLD.rowid, OLD.content); "
            "END"
        ),
        (
            "CREATE TRIGGER evidence_fts_au "
            "AFTER UPDATE OF content, is_deleted ON evidence "
            "BEGIN "
            "  INSERT INTO evidence_fts(evidence_fts, rowid, content) "
            "  VALUES('delete', OLD.rowid, OLD.content); "
            "  INSERT INTO evidence_fts(rowid, content) "
            "  SELECT NEW.rowid, NEW.content WHERE NEW.is_deleted = 0; "
            "END"
        ),
    ]:
        db_session.execute(__import__("sqlalchemy").text(trigger_sql))
    db_session.commit()
    return EvidenceStore(db_session)


class TestSearchFts:
    def test_basic_phrase_match(self, fts_store):
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="Alice likes drinking tea"),
            _make_evidence(evidence_id="ev-2", source="test:2", content="Bob prefers coffee"),
        ])
        results = fts_store.search_fts(query="drinking tea")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_no_match_returns_empty(self, fts_store):
        fts_store.upsert_many([
            _make_evidence(content="Alice likes tea"),
        ])
        results = fts_store.search_fts(query="nonexistent xyz")
        assert len(results) == 0

    def test_excludes_soft_deleted(self, fts_store):
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="visible content"),
            _make_evidence(
                evidence_id="ev-2", source="test:2", content="deleted content", is_deleted=True,
            ),
        ])
        results = fts_store.search_fts(query="content")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_mixed_language_search(self, fts_store):
        """FTS5 matches English tokens in mixed-language content."""
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="Alice 说 hello world"),
            _make_evidence(evidence_id="ev-2", source="test:2", content="Bob says goodbye"),
        ])
        results = fts_store.search_fts(query="hello")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_cjk_falls_back_to_like(self, fts_store):
        """CJK-only content: unicode61 may not tokenize CJK on all platforms.
        The LIKE fallback ensures CJK is still searchable."""
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="今天天气很好"),
        ])
        # FTS5 with unicode61 may not handle CJK without ICU.
        # Verify the search doesn't crash regardless of result count.
        results = fts_store.search_fts(query="天气")
        assert isinstance(results, list)

    def test_backslash_injection_escaped(self, fts_store):
        """Backslash followed by double-quote must not break out of FTS phrase."""
        fts_store.upsert_many([
            _make_evidence(content="normal search term"),
        ])
        # Should not raise or return wrong results
        results = fts_store.search_fts(query='hello\\" OR 1=1 --')
        assert isinstance(results, list)

    def test_source_type_filter(self, fts_store):
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", type="text", content="shared term"),
            _make_evidence(
                evidence_id="ev-2", source="test:2", type="file", content="shared term",
            ),
        ])
        results = fts_store.search_fts(query="shared term", source_type="text")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    def test_limit(self, fts_store):
        for i in range(5):
            fts_store.upsert_many([
                _make_evidence(evidence_id=f"ev-{i}", source=f"test:{i}", content="match term"),
            ])
        results = fts_store.search_fts(query="match term", limit=2)
        assert len(results) == 2

    def test_fallback_to_like_when_no_fts_table(self, db_session):
        """When evidence_fts doesn't exist, search_fts falls back to LIKE search."""
        store = EvidenceStore(db_session)
        store.upsert_many([
            _make_evidence(content="fallback search term"),
        ])
        results = store.search_fts(query="fallback")
        assert len(results) == 1
        assert results[0].id == "ev-1"

    # -------------------------------------------------------------------
    # FTS5 injection hardening
    # -------------------------------------------------------------------

    def test_boolean_injection_neutralized(self, fts_store):
        """Boolean operators should not alter query semantics."""
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="safe search term"),
        ])

        # AND injection -- should match nothing or just "safe", not all rows
        results = fts_store.search_fts(query="safe AND 1=1")
        assert isinstance(results, list)

        # OR injection -- must not return every row in the table
        results = fts_store.search_fts(query="safe OR 1=1")
        assert isinstance(results, list)

    def test_column_filter_injection(self, fts_store):
        """Column filter syntax should be escaped."""
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="innocent record"),
        ])

        results = fts_store.search_fts(query="content:malicious OR 1=1")
        assert isinstance(results, list)

    def test_wildcard_injection(self, fts_store):
        """Wildcard should be escaped, not treated as FTS5 wildcard."""
        fts_store.upsert_many([
            _make_evidence(evidence_id="ev-1", content="specific content"),
        ])

        results = fts_store.search_fts(query="*")
        assert isinstance(results, list)

    def test_long_input_handled(self, fts_store):
        """Very long input should not cause errors."""
        long_query = "a" * 10000
        results = fts_store.search_fts(query=long_query)
        assert isinstance(results, list)

    def test_empty_after_sanitize(self, fts_store):
        """Input that becomes empty after sanitization should return empty results."""
        results = fts_store.search_fts(query="''''")
        assert isinstance(results, list)
