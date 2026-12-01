"""Unit tests for card_helpers pure helper functions."""

from __future__ import annotations

from datetime import timezone
from typing import Any
from unittest.mock import MagicMock

from openeternal.core.memory.multi_level import PromotionDecisionBasis
from openeternal.core.recall.card_helpers import (
    _evidence_binds_person,
    budget_select_by_level,
    build_category_suggestions,
    build_timeline,
    category_label_for_entity_key,
    category_reason,
    category_type_for_entity_key,
    claim_is_relevant,
    claim_payload,
    claim_sort_key,
    evidence_payload,
    get_attr,
    has_deleted_support_only,
    is_active_claim_state,
    is_flagged_claim_state,
    is_person_entity_key,
    parse_iso_utc,
    parse_json_list,
    promotion_decision_basis_payload,
    row_mentions_person,
    safe_max_iso,
    safe_min_iso,
    strip_rerank_fields,
    timeline_bucket_label,
)

# ---------------------------------------------------------------------------
# ISO / time helpers
# ---------------------------------------------------------------------------


class TestSafeMinIso:
    def test_earlier_date_wins(self) -> None:
        result = safe_min_iso("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z")
        assert result == "2026-01-01T00:00:00Z"

    def test_later_date_wins_reversed(self) -> None:
        result = safe_min_iso("2026-12-01T00:00:00Z", "2026-01-01T00:00:00Z")
        assert result == "2026-01-01T00:00:00Z"

    def test_equal_dates_returns_first(self) -> None:
        result = safe_min_iso("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")
        assert result == "2026-01-01T00:00:00Z"

    def test_fallback_to_lexicographic_on_invalid(self) -> None:
        result = safe_min_iso("abc", "def")
        assert result == "abc"


class TestSafeMaxIso:
    def test_later_date_wins(self) -> None:
        result = safe_max_iso("2026-01-01T00:00:00Z", "2026-06-01T00:00:00Z")
        assert result == "2026-06-01T00:00:00Z"

    def test_earlier_date_wins_reversed(self) -> None:
        result = safe_max_iso("2026-12-01T00:00:00Z", "2026-01-01T00:00:00Z")
        assert result == "2026-12-01T00:00:00Z"

    def test_fallback_to_lexicographic_on_invalid(self) -> None:
        result = safe_max_iso("abc", "def")
        assert result == "def"


class TestParseIsoUtc:
    def test_valid_z_suffix(self) -> None:
        result = parse_iso_utc("2026-01-15T10:00:00Z")
        assert result is not None
        assert result.tzinfo == timezone.utc

    def test_none_returns_none(self) -> None:
        assert parse_iso_utc(None) is None

    def test_empty_string_returns_none(self) -> None:
        assert parse_iso_utc("") is None

    def test_invalid_returns_none(self) -> None:
        assert parse_iso_utc("garbage") is None

    def test_converts_offset_to_utc(self) -> None:
        result = parse_iso_utc("2026-01-15T18:00:00+08:00")
        assert result is not None
        assert result.hour == 10  # 18:00+08 = 10:00 UTC


# ---------------------------------------------------------------------------
# Claim state / entity helpers
# ---------------------------------------------------------------------------


class TestIsActiveClaimState:
    def test_active_returns_true(self) -> None:
        assert is_active_claim_state("active") is True

    def test_flagged_returns_false(self) -> None:
        assert is_active_claim_state("flagged") is False

    def test_none_returns_false(self) -> None:
        assert is_active_claim_state(None) is False

    def test_whitespace_only_returns_false(self) -> None:
        assert is_active_claim_state("   ") is False


class TestIsFlaggedClaimState:
    def test_flagged_returns_true(self) -> None:
        assert is_flagged_claim_state("flagged") is True

    def test_active_returns_false(self) -> None:
        assert is_flagged_claim_state("active") is False

    def test_none_returns_false(self) -> None:
        assert is_flagged_claim_state(None) is False


class TestIsPersonEntityKey:
    def test_person_colon_prefix(self) -> None:
        assert is_person_entity_key("person:alice") is True

    def test_person_dot_prefix(self) -> None:
        assert is_person_entity_key("person.alice") is True

    def test_topic_prefix_returns_false(self) -> None:
        assert is_person_entity_key("topic:cooking") is False

    def test_empty_returns_false(self) -> None:
        assert is_person_entity_key("") is False

    def test_none_returns_false(self) -> None:
        assert is_person_entity_key(None) is False


# ---------------------------------------------------------------------------
# Attribute / JSON helpers
# ---------------------------------------------------------------------------


class TestGetAttr:
    def test_dict_key_present(self) -> None:
        assert get_attr({"a": "b"}, "a") == "b"

    def test_dict_key_missing(self) -> None:
        assert get_attr({"a": "b"}, "x") is None

    def test_dict_value_none(self) -> None:
        assert get_attr({"a": None}, "a") is None

    def test_object_attribute_present(self) -> None:
        obj = MagicMock()
        obj.foo = 42
        assert get_attr(obj, "foo") == "42"

    def test_object_attribute_missing(self) -> None:
        obj = MagicMock(spec=[])  # no attributes
        assert get_attr(obj, "missing") is None


class TestParseJsonList:
    def test_valid_list(self) -> None:
        assert parse_json_list('["a", "b", "c"]') == ["a", "b", "c"]

    def test_empty_list(self) -> None:
        assert parse_json_list("[]") == []

    def test_non_list_returns_empty(self) -> None:
        assert parse_json_list('{"key": "value"}') == []

    def test_invalid_json_returns_empty(self) -> None:
        assert parse_json_list("not json") == []

    def test_numeric_values_converted_to_str(self) -> None:
        assert parse_json_list("[1, 2, 3]") == ["1", "2", "3"]


# ---------------------------------------------------------------------------
# Claim sorting / filtering
# ---------------------------------------------------------------------------


class TestClaimSortKey:
    def test_sort_key_includes_rerank_score(self) -> None:
        claim = {"_rerank_score": 0.9, "memory_level": "long_term", "access_count": 5}
        key = claim_sort_key(claim)
        assert key[0] == 0.9
        assert key[1] == 3  # long_term priority
        assert key[2] == 5

    def test_sort_key_defaults(self) -> None:
        claim: dict[str, Any] = {}
        key = claim_sort_key(claim)
        assert key[0] == 0.0
        assert key[1] == 0
        assert key[2] == 0

    def test_session_level_lower_priority(self) -> None:
        claim = {"memory_level": "session"}
        key = claim_sort_key(claim)
        assert key[1] == 1


class TestStripRerankFields:
    def test_removes_rerank_fields(self) -> None:
        claim = {"id": "c1", "_rerank_score": 0.9, "_rerank_debug": "info"}
        result = strip_rerank_fields(claim)
        assert "_rerank_score" not in result
        assert "_rerank_debug" not in result
        assert result["id"] == "c1"

    def test_no_rerank_fields_unchanged(self) -> None:
        claim = {"id": "c1", "content": "test"}
        result = strip_rerank_fields(claim)
        assert result == {"id": "c1", "content": "test"}


class TestBudgetSelectByLevel:
    @staticmethod
    def _claim(
        cid: str,
        level: str,
        score: float = 0.5,
    ) -> dict[str, Any]:
        return {"id": cid, "memory_level": level, "_rerank_score": score}

    def test_empty_list_returns_empty(self) -> None:
        assert budget_select_by_level([], budget=10, level_ratios={"working": 1.0}) == []

    def test_none_ratios_flat_truncation(self) -> None:
        claims = [self._claim(f"c{i}", "working") for i in range(5)]
        result = budget_select_by_level(claims, budget=3, level_ratios=None)
        assert len(result) == 3
        assert result is not claims  # new list

    def test_single_level_degenerates(self) -> None:
        claims = [self._claim(f"c{i}", "working") for i in range(5)]
        result = budget_select_by_level(claims, budget=3, level_ratios={"working": 1.0})
        assert len(result) == 3

    def test_multi_level_respects_ratios(self) -> None:
        claims = (
            [self._claim(f"lt{i}", "long_term", 0.9 - i * 0.1) for i in range(10)]
            + [self._claim(f"w{i}", "working", 0.8 - i * 0.1) for i in range(10)]
            + [self._claim(f"s{i}", "session", 0.7 - i * 0.1) for i in range(10)]
        )
        result = budget_select_by_level(
            claims,
            budget=10,
            level_ratios={"long_term": 0.5, "working": 0.3, "session": 0.2},
        )
        assert len(result) == 10
        levels = [c["memory_level"] for c in result]
        assert levels.count("long_term") == 5
        assert levels.count("working") == 3
        assert levels.count("session") == 2

    def test_insufficient_fills_from_others(self) -> None:
        # Only 1 long_term claim available, but ratio requests 5
        claims = (
            [self._claim("lt0", "long_term", 0.9)]
            + [self._claim(f"w{i}", "working", 0.8 - i * 0.1) for i in range(10)]
        )
        result = budget_select_by_level(
            claims,
            budget=5,
            level_ratios={"long_term": 0.8, "working": 0.2},
        )
        assert len(result) == 5
        levels = [c["memory_level"] for c in result]
        assert levels.count("long_term") == 1
        assert levels.count("working") == 4

    def test_budget_exceeds_total_returns_all(self) -> None:
        claims = [self._claim("c0", "working"), self._claim("c1", "session")]
        result = budget_select_by_level(claims, budget=100, level_ratios={"working": 0.5, "session": 0.5})
        assert len(result) == 2

    def test_budget_zero_returns_empty(self) -> None:
        claims = [self._claim("c0", "working")]
        result = budget_select_by_level(claims, budget=0, level_ratios={"working": 1.0})
        assert result == []

    def test_unnormalized_ratios_work(self) -> None:
        claims = (
            [self._claim(f"w{i}", "working") for i in range(5)]
            + [self._claim(f"s{i}", "session") for i in range(5)]
        )
        result = budget_select_by_level(
            claims,
            budget=4,
            level_ratios={"working": 3.0, "session": 1.0},
        )
        assert len(result) == 4
        levels = [c["memory_level"] for c in result]
        assert levels.count("working") == 3
        assert levels.count("session") == 1

    def test_unknown_level_in_data_not_in_ratios(self) -> None:
        claims = (
            [self._claim("c0", "working", 0.9)]
            + [self._claim("c1", "unknown_level", 0.8)]
        )
        result = budget_select_by_level(
            claims,
            budget=2,
            level_ratios={"working": 0.5},
        )
        assert len(result) == 2


# ---------------------------------------------------------------------------
# Payload builders
# ---------------------------------------------------------------------------


class TestEvidencePayload:
    def test_basic_fields(self) -> None:
        row = MagicMock()
        row.id = "ev-001"
        row.type = "text"
        row.captured_at = "2026-01-01T00:00:00Z"
        row.source = "wechat"
        row.is_deleted = False
        row.metadata_dict.return_value = {"people": ["alice", "bob"]}
        result = evidence_payload(row)
        assert result["id"] == "ev-001"
        assert result["type"] == "text"
        assert result["people"] == ["alice", "bob"]
        assert result["is_deleted"] is False

    def test_missing_people_in_metadata(self) -> None:
        row = MagicMock()
        row.id = "ev-002"
        row.type = "chat"
        row.captured_at = "2026-01-01T00:00:00Z"
        row.source = "test"
        row.is_deleted = False
        row.metadata_dict.return_value = {}
        result = evidence_payload(row)
        assert result["people"] == []

    def test_non_list_people_fallback(self) -> None:
        row = MagicMock()
        row.id = "ev-003"
        row.type = "text"
        row.captured_at = "2026-01-01T00:00:00Z"
        row.source = "test"
        row.is_deleted = False
        row.metadata_dict.return_value = {"people": "alice"}
        result = evidence_payload(row)
        assert result["people"] == []


class TestClaimPayload:
    def test_basic_fields(self) -> None:
        row = MagicMock()
        row.id = "c1"
        row.claim_type = "person_attribute"
        row.entity_key = "person:alice"
        row.content = "likes coffee"
        row.confidence = 0.9
        row.state = "active"
        row.created_at = "2026-01-01T00:00:00Z"
        row.evidence_ids_list.return_value = ["ev-001"]
        row.metadata_dict.return_value = {"key": "value"}
        row.memory_level = "working"
        row.access_count = 3
        row.last_accessed_at = "2026-01-02T00:00:00Z"
        row.expires_at = None
        row.promoted_from = None
        result = claim_payload(row)
        assert result["id"] == "c1"
        assert result["confidence"] == 0.9
        assert result["evidence_ids"] == ["ev-001"]
        assert result["memory_level"] == "working"
        assert result["access_count"] == 3


class TestPromotionDecisionBasisPayload:
    def test_converts_dataclass_to_dict(self) -> None:
        basis = PromotionDecisionBasis(
            matched_on="access_count",
            access_count=5,
            promote_after_accesses=5,
            days_since_created=10,
            promote_after_days=7,
            confidence=0.9,
            min_confidence_for_promote=0.7,
        )
        result = promotion_decision_basis_payload(basis)
        assert result["matched_on"] == "access_count"
        assert result["access_count"] == 5
        assert result["confidence"] == 0.9


# ---------------------------------------------------------------------------
# Row relevance / filtering
# ---------------------------------------------------------------------------


class TestRowMentionsPerson:
    def test_person_in_metadata_people(self) -> None:
        row = MagicMock()
        row.metadata_dict.return_value = {"people": ["alice", "bob"]}
        assert row_mentions_person(row, "alice") is True

    def test_person_not_in_metadata(self) -> None:
        row = MagicMock()
        row.metadata_dict.return_value = {"people": ["bob"]}
        assert row_mentions_person(row, "alice") is False

    def test_no_people_key(self) -> None:
        row = MagicMock()
        row.metadata_dict.return_value = {}
        assert row_mentions_person(row, "alice") is False

    def test_people_not_a_list(self) -> None:
        row = MagicMock()
        row.metadata_dict.return_value = {"people": "alice"}
        assert row_mentions_person(row, "alice") is False


class TestClaimIsRelevant:
    def test_direct_entity_key_match(self) -> None:
        row = MagicMock()
        row.entity_key = "person:alice"
        assert claim_is_relevant(row, person_key="person:alice", matched_evidence_ids=set()) is True

    def test_person_entity_key_no_match(self) -> None:
        row = MagicMock()
        row.entity_key = "person:bob"
        assert (
            claim_is_relevant(row, person_key="person:alice", matched_evidence_ids=set()) is False
        )

    def test_non_person_entity_with_matching_evidence(self) -> None:
        row = MagicMock()
        row.entity_key = "topic:cooking"
        row.evidence_ids_list.return_value = ["ev-001", "ev-002"]
        assert (
            claim_is_relevant(row, person_key="person:alice", matched_evidence_ids={"ev-001"})
            is True
        )

    def test_non_person_entity_no_matching_evidence(self) -> None:
        row = MagicMock()
        row.entity_key = "topic:cooking"
        row.evidence_ids_list.return_value = ["ev-003"]
        assert (
            claim_is_relevant(row, person_key="person:alice", matched_evidence_ids={"ev-001"})
            is False
        )

    def test_non_person_entity_with_metadata_binding(self) -> None:
        row = MagicMock()
        row.entity_key = "user.food.preference"
        row.evidence_ids_list.return_value = ["ev-001"]
        ev_meta = {"ev-001": {"people": ["person:alice"]}}
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids={"ev-001"},
                evidence_metadata_by_id=ev_meta,
            )
            is True
        )

    def test_non_person_entity_without_metadata_binding(self) -> None:
        row = MagicMock()
        row.entity_key = "user.food.preference"
        row.evidence_ids_list.return_value = ["ev-001"]
        ev_meta = {"ev-001": {"people": ["person:bob"]}}
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids={"ev-001"},
                evidence_metadata_by_id=ev_meta,
            )
            is False
        )

    def test_non_person_entity_no_people_in_metadata(self) -> None:
        row = MagicMock()
        row.entity_key = "topic:cooking"
        row.evidence_ids_list.return_value = ["ev-001"]
        ev_meta = {"ev-001": {"tags": ["food"]}}
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids={"ev-001"},
                evidence_metadata_by_id=ev_meta,
            )
            is False
        )

    def test_non_person_entity_mixed_evidence_binding(self) -> None:
        row = MagicMock()
        row.entity_key = "user.project.alpha"
        row.evidence_ids_list.return_value = ["ev-001", "ev-002"]
        ev_meta = {
            "ev-001": {"people": ["person:bob"]},
            "ev-002": {"people": ["person:alice"]},
        }
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids={"ev-001", "ev-002"},
                evidence_metadata_by_id=ev_meta,
            )
            is True
        )

    def test_non_person_entity_evidence_not_in_metadata(self) -> None:
        row = MagicMock()
        row.entity_key = "user.food.preference"
        row.evidence_ids_list.return_value = ["ev-001"]
        ev_meta: dict[str, dict[str, Any]] = {}
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids={"ev-001"},
                evidence_metadata_by_id=ev_meta,
            )
            is False
        )

    def test_person_entity_always_relevant_regardless_of_metadata(self) -> None:
        row = MagicMock()
        row.entity_key = "person:alice"
        assert (
            claim_is_relevant(
                row,
                person_key="person:alice",
                matched_evidence_ids=set(),
                evidence_metadata_by_id={},
            )
            is True
        )


class TestEvidenceBindsPerson:
    def test_none_metadata(self) -> None:
        assert _evidence_binds_person(None, "person:alice") is False

    def test_empty_metadata(self) -> None:
        assert _evidence_binds_person({}, "person:alice") is False

    def test_no_people_key(self) -> None:
        assert _evidence_binds_person({"tags": ["food"]}, "person:alice") is False

    def test_people_not_list(self) -> None:
        assert _evidence_binds_person({"people": "person:alice"}, "person:alice") is False

    def test_person_in_people_list(self) -> None:
        meta = {"people": ["person:alice", "person:bob"]}
        assert _evidence_binds_person(meta, "person:alice") is True

    def test_person_not_in_people_list(self) -> None:
        meta = {"people": ["person:bob"]}
        assert _evidence_binds_person(meta, "person:alice") is False

    def test_empty_people_list(self) -> None:
        assert _evidence_binds_person({"people": []}, "person:alice") is False


class TestHasDeletedSupportOnly:
    def test_returns_false_when_no_evidence(self) -> None:
        assert has_deleted_support_only(claim_rows=[], matched_evidence_rows=[]) is False

    def test_returns_true_when_all_evidence_deleted(self) -> None:
        claim_row = MagicMock()
        claim_row.evidence_ids_list.return_value = ["ev-001"]
        evidence_row = MagicMock()
        evidence_row.id = "ev-001"
        evidence_row.is_deleted = True
        assert (
            has_deleted_support_only(claim_rows=[claim_row], matched_evidence_rows=[evidence_row])
            is True
        )

    def test_returns_false_when_some_evidence_not_deleted(self) -> None:
        claim_row = MagicMock()
        claim_row.evidence_ids_list.return_value = ["ev-001", "ev-002"]
        ev1 = MagicMock()
        ev1.id = "ev-001"
        ev1.is_deleted = True
        ev2 = MagicMock()
        ev2.id = "ev-002"
        ev2.is_deleted = False
        assert (
            has_deleted_support_only(claim_rows=[claim_row], matched_evidence_rows=[ev1, ev2])
            is False
        )

    def test_returns_false_when_evidence_id_not_in_known_set(self) -> None:
        claim_row = MagicMock()
        claim_row.evidence_ids_list.return_value = ["ev-unknown"]
        evidence_row = MagicMock()
        evidence_row.id = "ev-001"
        evidence_row.is_deleted = True
        assert (
            has_deleted_support_only(claim_rows=[claim_row], matched_evidence_rows=[evidence_row])
            is False
        )


# ---------------------------------------------------------------------------
# Category helpers
# ---------------------------------------------------------------------------


class TestCategoryTypeForEntityKey:
    def test_topic_prefix(self) -> None:
        assert category_type_for_entity_key("topic:cooking") == "topic"

    def test_project_prefix(self) -> None:
        assert category_type_for_entity_key("user.project.alpha") == "project"

    def test_preference_prefix(self) -> None:
        assert category_type_for_entity_key("user.preference.theme") == "preference"

    def test_person_prefix_returns_none(self) -> None:
        assert category_type_for_entity_key("person:alice") is None

    def test_empty_string_returns_none(self) -> None:
        assert category_type_for_entity_key("") is None


class TestCategoryLabelForEntityKey:
    def test_topic_label(self) -> None:
        assert category_label_for_entity_key("topic:cooking", "topic") == "cooking"

    def test_project_label_with_dots(self) -> None:
        assert category_label_for_entity_key("user.project.alpha_beta", "project") == "alpha beta"

    def test_preference_label_with_dashes(self) -> None:
        assert (
            category_label_for_entity_key("user.preference.dark-mode", "preference") == "dark mode"
        )

    def test_empty_label_falls_back_to_entity_key(self) -> None:
        assert category_label_for_entity_key("topic:", "topic") == "topic:"


class TestCategoryReason:
    def test_topic_reason(self) -> None:
        result = category_reason("topic")
        assert "topic" in result
        assert "claims" in result


# ---------------------------------------------------------------------------
# Timeline builder helpers
# ---------------------------------------------------------------------------


class TestTimelineBucketLabel:
    def test_day_granularity(self) -> None:
        assert timeline_bucket_label("2026-01-15T10:00:00Z", "day") == "2026-01-15"

    def test_month_granularity(self) -> None:
        assert timeline_bucket_label("2026-01-15T10:00:00Z", "month") == "2026-01"

    def test_short_value_month(self) -> None:
        assert timeline_bucket_label("2026", "month") == "2026"

    def test_empty_value_returns_none(self) -> None:
        assert timeline_bucket_label("", "day") is None

    def test_none_value_returns_none(self) -> None:
        assert timeline_bucket_label(None, "day") is None


class TestBuildCategorySuggestions:
    def test_disabled_returns_empty(self) -> None:
        result = build_category_suggestions(
            claims=[],
            visible_evidence_ids=set(),
            include_category_suggestions=False,
        )
        assert result == []

    def test_topic_claim_with_visible_evidence(self) -> None:
        claims = [
            {
                "id": "c1",
                "entity_key": "topic:cooking",
                "evidence_ids": ["ev-001"],
                "content": "cooking content",
            }
        ]
        result = build_category_suggestions(
            claims=claims,
            visible_evidence_ids={"ev-001"},
            include_category_suggestions=True,
        )
        assert len(result) == 1
        assert result[0]["entity_key"] == "topic:cooking"
        assert result[0]["category_type"] == "topic"
        assert result[0]["support_claim_count"] == 1

    def test_non_category_entity_filtered_out(self) -> None:
        claims = [
            {
                "id": "c1",
                "entity_key": "person:alice",
                "evidence_ids": ["ev-001"],
            }
        ]
        result = build_category_suggestions(
            claims=claims,
            visible_evidence_ids={"ev-001"},
            include_category_suggestions=True,
        )
        assert result == []

    def test_sorted_by_support_count_desc(self) -> None:
        claims = [
            {"id": "c1", "entity_key": "topic:a", "evidence_ids": ["ev-001"]},
            {"id": "c2", "entity_key": "topic:b", "evidence_ids": ["ev-002"]},
            {"id": "c3", "entity_key": "topic:b", "evidence_ids": ["ev-003"]},
        ]
        result = build_category_suggestions(
            claims=claims,
            visible_evidence_ids={"ev-001", "ev-002", "ev-003"},
            include_category_suggestions=True,
        )
        # topic:b has 2 claims, should be first
        assert result[0]["entity_key"] == "topic:b"
        assert result[0]["support_claim_count"] == 2


class TestBuildTimeline:
    def test_disabled_returns_empty(self) -> None:
        result = build_timeline(
            evidence_rows=[],
            claims=[],
            session_memories=[],
            include_timeline=False,
            granularity="day",
            bucket_limit=10,
        )
        assert result == []

    def test_unsupported_granularity_raises(self) -> None:
        import pytest

        with pytest.raises(ValueError, match="unsupported"):
            build_timeline(
                evidence_rows=[],
                claims=[],
                session_memories=[],
                include_timeline=True,
                granularity="hour",
                bucket_limit=10,
            )

    def test_evidence_grouped_by_day(self) -> None:
        row1 = MagicMock()
        row1.id = "ev-001"
        row1.captured_at = "2026-01-15T10:00:00Z"
        row2 = MagicMock()
        row2.id = "ev-002"
        row2.captured_at = "2026-01-15T14:00:00Z"
        row3 = MagicMock()
        row3.id = "ev-003"
        row3.captured_at = "2026-01-16T10:00:00Z"

        result = build_timeline(
            evidence_rows=[row1, row2, row3],
            claims=[],
            session_memories=[],
            include_timeline=True,
            granularity="day",
            bucket_limit=10,
        )
        # Sorted descending, so 2026-01-16 first
        assert result[0]["bucket"] == "2026-01-16"
        assert result[0]["evidence_count"] == 1
        assert result[1]["bucket"] == "2026-01-15"
        assert result[1]["evidence_count"] == 2

    def test_month_granularity(self) -> None:
        row = MagicMock()
        row.id = "ev-001"
        row.captured_at = "2026-01-15T10:00:00Z"
        result = build_timeline(
            evidence_rows=[row],
            claims=[],
            session_memories=[],
            include_timeline=True,
            granularity="month",
            bucket_limit=10,
        )
        assert len(result) == 1
        assert result[0]["bucket"] == "2026-01"

    def test_bucket_limit_respected(self) -> None:
        rows = []
        for i in range(5):
            row = MagicMock()
            row.id = f"ev-{i:03d}"
            row.captured_at = f"2026-01-{15 + i:02d}T10:00:00Z"
            rows.append(row)
        result = build_timeline(
            evidence_rows=rows,
            claims=[],
            session_memories=[],
            include_timeline=True,
            granularity="day",
            bucket_limit=3,
        )
        assert len(result) == 3

    def test_session_memories_included(self) -> None:
        result = build_timeline(
            evidence_rows=[],
            claims=[],
            session_memories=[
                {"id": "sm-001", "created_at": "2026-01-15T10:00:00Z"},
                {"id": "sm-002", "created_at": "2026-01-15T12:00:00Z"},
            ],
            include_timeline=True,
            granularity="day",
            bucket_limit=10,
        )
        assert len(result) == 1
        assert result[0]["session_memory_count"] == 2
        assert "sm-001" in result[0]["session_memory_ids"]
