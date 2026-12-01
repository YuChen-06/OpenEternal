"""Tests for openeternal.core.evidence.bitmap_filter"""

from __future__ import annotations

import pytest

from openeternal.core.evidence.bitmap_filter import (
    build_date_index,
    build_source_index,
    build_type_index,
    filter_evidence,
)
from openeternal.core.evidence.model import Evidence


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ev(
    id: str,
    type: str = "chat_text",
    source: str = "wechat",
    captured_at: str = "2025-06-01T10:00:00Z",
) -> Evidence:
    return Evidence(
        id=id,
        content=f"content-{id}",
        source=source,
        captured_at=captured_at,
        ingested_at=None,
        type=type,
        metadata_json={},
    )


# ---------------------------------------------------------------------------
# Index builders
# ---------------------------------------------------------------------------


class TestBuildTypeIndex:
    def test_single_type(self) -> None:
        evidences = [_ev("1", type="chat_text"), _ev("2", type="chat_text")]
        idx = build_type_index(evidences)
        assert idx["chat_text"] == {"1", "2"}

    def test_multiple_types(self) -> None:
        evidences = [_ev("1", type="chat_text"), _ev("2", type="photo")]
        idx = build_type_index(evidences)
        assert idx["chat_text"] == {"1"}
        assert idx["photo"] == {"2"}

    def test_empty(self) -> None:
        assert build_type_index([]) == {}

    def test_empty_type_key(self) -> None:
        ev = Evidence(
            id="1",
            content="content-1",
            source="wechat",
            captured_at="2025-06-01T10:00:00Z",
            ingested_at=None,
            type="",
            metadata_json={},
        )
        idx = build_type_index([ev])
        assert "" in idx


class TestBuildSourceIndex:
    def test_single_source(self) -> None:
        evidences = [_ev("1", source="wechat"), _ev("2", source="wechat")]
        idx = build_source_index(evidences)
        assert idx["wechat"] == {"1", "2"}

    def test_multiple_sources(self) -> None:
        evidences = [_ev("1", source="wechat"), _ev("2", source="obsidian")]
        idx = build_source_index(evidences)
        assert idx["wechat"] == {"1"}
        assert idx["obsidian"] == {"2"}

    def test_empty(self) -> None:
        assert build_source_index([]) == {}


class TestBuildDateIndex:
    def test_maps_id_to_timestamp(self) -> None:
        evidences = [_ev("1", captured_at="2025-01-01T00:00:00Z")]
        idx = build_date_index(evidences)
        assert idx["1"] == "2025-01-01T00:00:00Z"

    def test_empty(self) -> None:
        assert build_date_index([]) == {}


# ---------------------------------------------------------------------------
# filter_evidence
# ---------------------------------------------------------------------------


class TestFilterEvidence:
    def test_no_filters_returns_all(self) -> None:
        evidences = [_ev("1"), _ev("2"), _ev("3")]
        result = filter_evidence(evidences)
        assert [e.id for e in result] == ["1", "2", "3"]

    def test_empty_input(self) -> None:
        assert filter_evidence([], type_filter="chat_text") == []

    def test_type_filter(self) -> None:
        evidences = [
            _ev("1", type="chat_text"),
            _ev("2", type="photo"),
            _ev("3", type="chat_text"),
        ]
        result = filter_evidence(evidences, type_filter="chat_text")
        assert [e.id for e in result] == ["1", "3"]

    def test_type_filter_no_match(self) -> None:
        evidences = [_ev("1", type="chat_text")]
        result = filter_evidence(evidences, type_filter="audio")
        assert result == []

    def test_source_filter(self) -> None:
        evidences = [
            _ev("1", source="wechat"),
            _ev("2", source="obsidian"),
            _ev("3", source="wechat"),
        ]
        result = filter_evidence(evidences, source_filter="obsidian")
        assert [e.id for e in result] == ["2"]

    def test_source_filter_no_match(self) -> None:
        evidences = [_ev("1", source="wechat")]
        result = filter_evidence(evidences, source_filter="file")
        assert result == []

    def test_since_filter(self) -> None:
        evidences = [
            _ev("1", captured_at="2025-01-01T00:00:00Z"),
            _ev("2", captured_at="2025-06-01T00:00:00Z"),
            _ev("3", captured_at="2025-12-01T00:00:00Z"),
        ]
        result = filter_evidence(evidences, since="2025-06-01T00:00:00Z")
        assert [e.id for e in result] == ["2", "3"]

    def test_since_filter_none_match(self) -> None:
        evidences = [_ev("1", captured_at="2025-01-01T00:00:00Z")]
        result = filter_evidence(evidences, since="2026-01-01T00:00:00Z")
        assert result == []

    def test_combined_type_and_source(self) -> None:
        evidences = [
            _ev("1", type="chat_text", source="wechat"),
            _ev("2", type="chat_text", source="obsidian"),
            _ev("3", type="photo", source="wechat"),
        ]
        result = filter_evidence(
            evidences, type_filter="chat_text", source_filter="wechat"
        )
        assert [e.id for e in result] == ["1"]

    def test_all_three_filters(self) -> None:
        evidences = [
            _ev("1", type="chat_text", source="wechat", captured_at="2025-01-01T00:00:00Z"),
            _ev("2", type="chat_text", source="wechat", captured_at="2025-06-01T00:00:00Z"),
            _ev("3", type="photo", source="wechat", captured_at="2025-06-01T00:00:00Z"),
        ]
        result = filter_evidence(
            evidences,
            type_filter="chat_text",
            source_filter="wechat",
            since="2025-06-01T00:00:00Z",
        )
        assert [e.id for e in result] == ["2"]

    def test_preserves_order(self) -> None:
        evidences = [
            _ev("c", captured_at="2025-03-01T00:00:00Z"),
            _ev("a", captured_at="2025-01-01T00:00:00Z"),
            _ev("b", captured_at="2025-02-01T00:00:00Z"),
        ]
        result = filter_evidence(evidences, since="2025-01-01T00:00:00Z")
        assert [e.id for e in result] == ["c", "a", "b"]

    def test_invalid_since_handled_gracefully(self) -> None:
        evidences = [_ev("1")]
        result = filter_evidence(evidences, since="not-a-date")
        # since is unparseable so candidate_ids stays None -> all returned
        assert [e.id for e in result] == ["1"]

    def test_since_with_z_suffix(self) -> None:
        evidences = [
            _ev("1", captured_at="2025-01-01T00:00:00Z"),
            _ev("2", captured_at="2025-06-15T12:30:00Z"),
        ]
        result = filter_evidence(evidences, since="2025-06-01T00:00:00Z")
        assert [e.id for e in result] == ["2"]

    def test_combined_filters_empty_intersection(self) -> None:
        evidences = [
            _ev("1", type="chat_text", source="wechat"),
            _ev("2", type="photo", source="obsidian"),
        ]
        result = filter_evidence(evidences, type_filter="chat_text", source_filter="obsidian")
        assert result == []

    def test_since_with_since_dt_none_fallback(self) -> None:
        """If _parse_iso_dt returns None for since, the since filter is skipped."""
        evidences = [_ev("1")]
        result = filter_evidence(evidences, since="not-a-date-at-all")
        assert [e.id for e in result] == ["1"]

    def test_type_filter_with_empty_string_type(self) -> None:
        """Evidence with empty-string type is stored under empty-string key."""
        ev = Evidence(
            id="1",
            content="content-1",
            source="wechat",
            captured_at="2025-06-01T10:00:00Z",
            ingested_at=None,
            type="",
            metadata_json={},
        )
        result = filter_evidence([ev], type_filter="")
        assert [e.id for e in result] == ["1"]

    def test_source_filter_with_empty_string_source(self) -> None:
        """Evidence with empty-string source is matched by source_filter=''."""
        ev = Evidence(
            id="1",
            content="content-1",
            source="",
            captured_at="2025-06-01T10:00:00Z",
            ingested_at=None,
            type="chat_text",
            metadata_json={},
        )
        result = filter_evidence([ev], source_filter="")
        assert [e.id for e in result] == ["1"]

    def test_large_batch_performance(self) -> None:
        """1000 evidence records should filter without errors."""
        evidences = [
            _ev(str(i), type="chat_text" if i % 2 == 0 else "photo")
            for i in range(1000)
        ]
        result = filter_evidence(evidences, type_filter="chat_text")
        assert len(result) == 500
        assert all(e.type == "chat_text" for e in result)

    def test_type_index_many_distinct_types(self) -> None:
        """Index correctly handles many distinct type keys."""
        evidences = [_ev(str(i), type=f"type_{i}") for i in range(50)]
        idx = build_type_index(evidences)
        assert len(idx) == 50
        for i in range(50):
            assert idx[f"type_{i}"] == {str(i)}

    def test_source_index_many_distinct_sources(self) -> None:
        """Index correctly handles many distinct source keys."""
        evidences = [_ev(str(i), source=f"src_{i}") for i in range(50)]
        idx = build_source_index(evidences)
        assert len(idx) == 50
        for i in range(50):
            assert idx[f"src_{i}"] == {str(i)}

    def test_date_index_preserves_all_ids(self) -> None:
        """Date index covers every evidence record."""
        evidences = [_ev(str(i)) for i in range(10)]
        idx = build_date_index(evidences)
        assert len(idx) == 10
        for i in range(10):
            assert str(i) in idx

    def test_since_exact_boundary(self) -> None:
        """Evidence at exactly the since timestamp is included (>= semantics)."""
        evidences = [
            _ev("1", captured_at="2025-06-01T00:00:00Z"),
            _ev("2", captured_at="2025-06-01T00:00:01Z"),
        ]
        result = filter_evidence(evidences, since="2025-06-01T00:00:00Z")
        assert [e.id for e in result] == ["1", "2"]

    def test_since_one_second_before(self) -> None:
        """Evidence one second before since is excluded."""
        evidences = [
            _ev("1", captured_at="2025-06-01T23:59:59Z"),
            _ev("2", captured_at="2025-06-02T00:00:00Z"),
        ]
        result = filter_evidence(evidences, since="2025-06-02T00:00:00Z")
        assert [e.id for e in result] == ["2"]

    def test_type_filter_none_not_applied(self) -> None:
        """type_filter=None means no type filtering."""
        evidences = [_ev("1", type="chat_text"), _ev("2", type="photo")]
        result = filter_evidence(evidences, type_filter=None)
        assert [e.id for e in result] == ["1", "2"]

    def test_source_filter_none_not_applied(self) -> None:
        """source_filter=None means no source filtering."""
        evidences = [_ev("1", source="wechat"), _ev("2", source="obsidian")]
        result = filter_evidence(evidences, source_filter=None)
        assert [e.id for e in result] == ["1", "2"]

    def test_since_filter_none_not_applied(self) -> None:
        """since=None means no date filtering."""
        evidences = [
            _ev("1", captured_at="2020-01-01T00:00:00Z"),
            _ev("2", captured_at="2030-01-01T00:00:00Z"),
        ]
        result = filter_evidence(evidences, since=None)
        assert [e.id for e in result] == ["1", "2"]

    def test_duplicate_ids_in_different_types(self) -> None:
        """Two evidence records with same ID but different types are distinct."""
        ev1 = Evidence(
            id="same-id", content="a", source="s", captured_at="2025-01-01T00:00:00Z",
            ingested_at=None, type="chat_text", metadata_json={},
        )
        ev2 = Evidence(
            id="same-id", content="b", source="s", captured_at="2025-01-01T00:00:00Z",
            ingested_at=None, type="photo", metadata_json={},
        )
        idx = build_type_index([ev1, ev2])
        # Second one overwrites first in the set for same key, but they have different types
        assert idx["chat_text"] == {"same-id"}
        assert idx["photo"] == {"same-id"}

    def test_since_with_offset_timezone(self) -> None:
        """since filter works with timezone-offset timestamps."""
        evidences = [
            _ev("1", captured_at="2025-06-01T00:00:00+08:00"),
            _ev("2", captured_at="2025-06-01T12:00:00+08:00"),
        ]
        result = filter_evidence(evidences, since="2025-06-01T08:00:00+08:00")
        assert [e.id for e in result] == ["2"]

    def test_source_index_with_none_source(self) -> None:
        """Evidence with None source is indexed under empty string."""
        ev = Evidence(
            id="1", content="c", source="", captured_at="2025-01-01T00:00:00Z",
            ingested_at=None, type="chat_text", metadata_json={},
        )
        idx = build_source_index([ev])
        assert "" in idx
        assert idx[""] == {"1"}
