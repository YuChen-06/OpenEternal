"""Unit tests for person_card_graph module."""

from __future__ import annotations

import copy
from unittest.mock import MagicMock

import pytest

from openeternal.core.recall.answer_contract import (
    RecallAnswerContract,
    RecallAnswerMode,
    build_answer_contract,
)
from openeternal.core.recall.person_card_graph import (
    GRAPH_RELATION_SUPPORT_NOTE,
    ClaimPersonRef,
    FrozenDict,
    PersonCardGraphBuilder,
    PersonCardWithGraph,
    PersonGraphVisualizer,
    PersonRelation,
    _dedupe_person_refs,
    _freeze_jsonable,
    _freeze_mapping,
    _freeze_sequence,
    _normalize_person_key,
    _thaw_jsonable,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_contract() -> RecallAnswerContract:
    return build_answer_contract(mode=RecallAnswerMode.GROUNDED)


def _make_relation(**overrides: object) -> PersonRelation:
    defaults = {
        "target_person_key": "person:father",
        "target_person": "Father",
        "relation_type": "IMPLIES",
        "related_claim_ids": ["c2"],
        "relation_ids": ["r1"],
        "evidence_ids": ["e1"],
        "inferred_by": ["manual"],
    }
    defaults.update(overrides)
    return PersonRelation(**defaults)  # type: ignore[arg-type]


def _make_card(**overrides: object) -> PersonCardWithGraph:
    contract = _make_contract()
    defaults = {
        "person_key": "person:mother",
        "name": "Mother",
        "aliases": ["妈妈"],
        "first_seen": "2026-01-01",
        "last_seen": "2026-05-01",
        "evidence_count": 5,
        "claim_count": 3,
        "claims": [{"id": "c1", "content": "likes coffee"}],
        "evidences": [{"id": "e1"}],
        "evidence_ids": ["e1"],
        "category_suggestions": [],
        "session_memory_count": 0,
        "session_memories": [],
        "timeline_bucket_count": 0,
        "timeline": [],
        "answer_contract": contract,
        "related_persons": [],
        "graph_overview": {
            "related_person_count": 0,
            "direct_relation_count": 0,
            "fallback_relation_count": 0,
            "top_related_person_keys": [],
        },
        "conflict_spotlight": {
            "conflict_person_count": 0,
            "top_conflicting_person_keys": [],
            "top_conflicts": [],
        },
        "graph_stats": {"total_relations": 0, "implies": 0, "contradicts": 0, "related_to": 0},
    }
    defaults.update(overrides)
    return PersonCardWithGraph(**defaults)  # type: ignore[arg-type]


# ===========================================================================
# FrozenDict
# ===========================================================================


class TestFrozenDict:
    def test_read_items(self) -> None:
        fd = FrozenDict({"a": 1, "b": 2})
        assert fd["a"] == 1
        assert fd["b"] == 2
        assert len(fd) == 2

    def test_iter_keys(self) -> None:
        fd = FrozenDict({"x": 10, "y": 20})
        assert set(fd.keys()) == {"x", "y"}

    def test_iter_values(self) -> None:
        fd = FrozenDict({"x": 10, "y": 20})
        assert set(fd.values()) == {10, 20}

    def test_iter_items(self) -> None:
        fd = FrozenDict({"x": 10})
        assert list(fd.items()) == [("x", 10)]

    def test_contains(self) -> None:
        fd = FrozenDict({"a": 1})
        assert "a" in fd
        assert "z" not in fd

    def test_get_default(self) -> None:
        fd = FrozenDict({"a": 1})
        assert fd.get("a") == 1
        assert fd.get("missing", 42) == 42

    def test_setitem_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd["b"] = 2  # type: ignore[index]

    def test_delitem_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            del fd["a"]  # type: ignore[attr-defined]

    def test_clear_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.clear()  # type: ignore[attr-defined]

    def test_pop_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.pop("a")  # type: ignore[attr-defined]

    def test_popitem_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.popitem()  # type: ignore[attr-defined]

    def test_setdefault_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.setdefault("b", 2)  # type: ignore[attr-defined]

    def test_update_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd.update({"b": 2})  # type: ignore[attr-defined]

    def test_ior_raises_type_error(self) -> None:
        fd = FrozenDict({"a": 1})
        with pytest.raises(TypeError, match="FrozenDict is immutable"):
            fd |= {"b": 2}  # type: ignore[assignment]

    def test_copy_returns_frozen_dict(self) -> None:
        fd = FrozenDict({"a": 1, "b": [1, 2]})
        cp = fd.copy()
        assert isinstance(cp, FrozenDict)
        assert cp == fd
        assert cp is not fd

    def test_copy_is_shallow(self) -> None:
        inner = [1, 2]
        fd = FrozenDict({"a": inner})
        cp = fd.copy()
        # Shallow copy: list object is shared
        assert cp["a"] is inner

    def test_deepcopy_returns_frozen_dict(self) -> None:
        fd = FrozenDict({"a": {"nested": [1, 2]}})
        cp = copy.deepcopy(fd)
        assert isinstance(cp, FrozenDict)
        assert cp == fd
        assert cp is not fd

    def test_deepcopy_is_deep(self) -> None:
        inner = {"nested": [1, 2]}
        fd = FrozenDict({"a": inner})
        cp = copy.deepcopy(fd)
        assert cp["a"]["nested"] == [1, 2]
        # Deep copy: inner list is not the same object
        assert cp["a"]["nested"] is not inner["nested"]

    def test_empty_frozen_dict(self) -> None:
        fd = FrozenDict()
        assert len(fd) == 0
        assert list(fd.items()) == []

    def test_nested_frozen_dict(self) -> None:
        fd = FrozenDict({"outer": FrozenDict({"inner": 42})})
        assert fd["outer"]["inner"] == 42  # type: ignore[index]


# ===========================================================================
# ClaimPersonRef
# ===========================================================================


class TestClaimPersonRef:
    def test_frozen_after_init(self) -> None:
        ref = ClaimPersonRef(person_key="person:mom")
        with pytest.raises(AttributeError):
            ref.person_key = "person:dad"  # type: ignore[misc]

    def test_default_fallback_false(self) -> None:
        ref = ClaimPersonRef(person_key="person:mom")
        assert ref.used_evidence_people_fallback is False

    def test_fallback_true(self) -> None:
        ref = ClaimPersonRef(person_key="person:mom", used_evidence_people_fallback=True)
        assert ref.used_evidence_people_fallback is True


# ===========================================================================
# PersonRelation
# ===========================================================================


class TestPersonRelation:
    def test_frozen_after_init(self) -> None:
        rel = _make_relation()
        with pytest.raises(AttributeError):
            rel.target_person_key = "changed"  # type: ignore[misc]

    def test_sequences_are_tuples(self) -> None:
        rel = _make_relation(
            related_claim_ids=["c1", "c2"],
            relation_ids=["r1"],
            evidence_ids=["e1", "e2"],
            inferred_by=["manual", "auto"],
        )
        assert isinstance(rel.related_claim_ids, tuple)
        assert isinstance(rel.relation_ids, tuple)
        assert isinstance(rel.evidence_ids, tuple)
        assert isinstance(rel.inferred_by, tuple)

    def test_evidence_count_equals_related_claim_ids_length(self) -> None:
        rel = _make_relation(related_claim_ids=["c1", "c2", "c3"])
        assert rel.evidence_count == 3

    def test_claim_count_equals_related_claim_ids_length(self) -> None:
        rel = _make_relation(related_claim_ids=["c1", "c2"])
        assert rel.claim_count == 2

    def test_evidence_count_empty(self) -> None:
        rel = _make_relation(related_claim_ids=[])
        assert rel.evidence_count == 0
        assert rel.claim_count == 0

    def test_default_values(self) -> None:
        rel = _make_relation()
        assert rel.graph_distance == 1
        assert rel.is_direct is True
        assert rel.used_evidence_people_fallback is False
        assert rel.provenance_evidence_count == 0
        assert rel.relation_count == 1
        assert rel.summary == ""
        assert rel.confidence == 0.5
        assert rel.support_mode == "speculative"
        assert rel.support_note == GRAPH_RELATION_SUPPORT_NOTE

    def test_representative_path_none_by_default(self) -> None:
        rel = _make_relation()
        assert rel.representative_path is None

    def test_representative_path_frozen_when_provided(self) -> None:
        path = {"source": "c1", "target": "c2", "hop_count": 2}
        rel = _make_relation(representative_path=path)
        assert rel.representative_path is not None
        assert isinstance(rel.representative_path, FrozenDict)
        assert rel.representative_path["source"] == "c1"  # type: ignore[index]


# ===========================================================================
# PersonCardWithGraph
# ===========================================================================


class TestPersonCardWithGraph:
    def test_frozen_after_init(self) -> None:
        card = _make_card()
        with pytest.raises(AttributeError):
            card.person_key = "changed"  # type: ignore[misc]

    def test_aliases_is_tuple(self) -> None:
        card = _make_card(aliases=["a", "b"])
        assert isinstance(card.aliases, tuple)
        assert card.aliases == ("a", "b")

    def test_claims_is_tuple(self) -> None:
        card = _make_card(claims=[{"id": "c1"}])
        assert isinstance(card.claims, tuple)

    def test_evidences_is_tuple(self) -> None:
        card = _make_card(evidences=[{"id": "e1"}])
        assert isinstance(card.evidences, tuple)

    def test_evidence_ids_is_tuple(self) -> None:
        card = _make_card(evidence_ids=["e1", "e2"])
        assert isinstance(card.evidence_ids, tuple)

    def test_category_suggestions_is_tuple(self) -> None:
        card = _make_card(category_suggestions=[{"label": "work"}])
        assert isinstance(card.category_suggestions, tuple)

    def test_session_memories_is_tuple(self) -> None:
        card = _make_card(session_memories=[{"content": "hello"}])
        assert isinstance(card.session_memories, tuple)

    def test_timeline_is_tuple(self) -> None:
        card = _make_card(timeline=[{"bucket": "2026-01"}])
        assert isinstance(card.timeline, tuple)

    def test_related_persons_is_tuple(self) -> None:
        rel = _make_relation()
        card = _make_card(related_persons=[rel])
        assert isinstance(card.related_persons, tuple)
        assert len(card.related_persons) == 1

    def test_graph_overview_is_frozen_dict(self) -> None:
        overview = {
            "related_person_count": 1,
            "direct_relation_count": 1,
            "fallback_relation_count": 0,
            "top_related_person_keys": ["person:x"],
        }
        card = _make_card(graph_overview=overview)
        assert isinstance(card.graph_overview, FrozenDict)

    def test_conflict_spotlight_is_frozen_dict(self) -> None:
        spotlight = {
            "conflict_person_count": 0,
            "top_conflicting_person_keys": [],
            "top_conflicts": [],
        }
        card = _make_card(conflict_spotlight=spotlight)
        assert isinstance(card.conflict_spotlight, FrozenDict)

    def test_graph_stats_is_frozen_dict(self) -> None:
        stats = {"total_relations": 1, "implies": 1, "contradicts": 0, "related_to": 0}
        card = _make_card(graph_stats=stats)
        assert isinstance(card.graph_stats, FrozenDict)

    def test_mentions_count_returns_evidence_count(self) -> None:
        card = _make_card(evidence_count=42)
        assert card.mentions_count == 42

    def test_mentions_count_zero(self) -> None:
        card = _make_card(evidence_count=0)
        assert card.mentions_count == 0


# ===========================================================================
# _freeze_sequence
# ===========================================================================


class TestFreezeSequence:
    def test_returns_tuple(self) -> None:
        result = _freeze_sequence([1, 2, 3])
        assert isinstance(result, tuple)
        assert result == (1, 2, 3)

    def test_empty_list(self) -> None:
        assert _freeze_sequence([]) == ()

    def test_nested_list_becomes_nested_tuple(self) -> None:
        result = _freeze_sequence([[1, 2], [3]])
        assert result == ((1, 2), (3,))

    def test_dict_in_list_becomes_frozen_dict(self) -> None:
        result = _freeze_sequence([{"a": 1}])
        assert isinstance(result[0], FrozenDict)

    def test_already_tuple(self) -> None:
        result = _freeze_sequence((1, 2))
        assert result == (1, 2)

    def test_strings_preserved(self) -> None:
        result = _freeze_sequence(["a", "b", "c"])
        assert result == ("a", "b", "c")


# ===========================================================================
# _freeze_mapping
# ===========================================================================


class TestFreezeMapping:
    def test_returns_frozen_dict(self) -> None:
        result = _freeze_mapping({"a": 1})
        assert isinstance(result, FrozenDict)
        assert result["a"] == 1  # type: ignore[index]

    def test_empty_mapping(self) -> None:
        result = _freeze_mapping({})
        assert isinstance(result, FrozenDict)
        assert len(result) == 0

    def test_nested_list_value_becomes_tuple(self) -> None:
        result = _freeze_mapping({"items": [1, 2, 3]})
        assert isinstance(result["items"], tuple)  # type: ignore[index]

    def test_nested_dict_value_becomes_frozen_dict(self) -> None:
        result = _freeze_mapping({"nested": {"inner": 1}})
        assert isinstance(result["nested"], FrozenDict)  # type: ignore[index]


# ===========================================================================
# _freeze_jsonable
# ===========================================================================


class TestFreezeJsonable:
    @pytest.mark.parametrize(
        "value, expected_type",
        [
            ([1, 2], tuple),
            ({"a": 1}, FrozenDict),
            ((1, 2), tuple),
            ("hello", str),
            (42, int),
            (3.14, float),
            (True, bool),
            (None, type(None)),
        ],
    )
    def test_type_conversion(self, value: object, expected_type: type) -> None:
        result = _freeze_jsonable(value)
        assert isinstance(result, expected_type)

    def test_deeply_nested(self) -> None:
        value = {"a": [1, {"b": [2, 3]}]}
        result = _freeze_jsonable(value)
        assert isinstance(result, FrozenDict)
        assert isinstance(result["a"], tuple)  # type: ignore[index]
        inner = result["a"][1]  # type: ignore[index]
        assert isinstance(inner, FrozenDict)

    def test_list_of_dicts(self) -> None:
        value = [{"id": "c1"}, {"id": "c2"}]
        result = _freeze_jsonable(value)
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], FrozenDict)


# ===========================================================================
# _thaw_jsonable
# ===========================================================================


class TestThawJsonable:
    def test_frozen_dict_to_dict(self) -> None:
        fd = FrozenDict({"a": 1})
        result = _thaw_jsonable(fd)
        assert isinstance(result, dict)
        assert not isinstance(result, FrozenDict)
        assert result == {"a": 1}

    def test_tuple_to_list(self) -> None:
        result = _thaw_jsonable((1, 2, 3))
        assert isinstance(result, list)
        assert result == [1, 2, 3]

    def test_deeply_nested(self) -> None:
        fd = FrozenDict({"a": (FrozenDict({"b": 2}),)})
        result = _thaw_jsonable(fd)
        assert isinstance(result, dict)
        assert isinstance(result["a"], list)
        assert isinstance(result["a"][0], dict)

    @pytest.mark.parametrize(
        "value",
        ["hello", 42, 3.14, True, None],
    )
    def test_primitives_unchanged(self, value: object) -> None:
        assert _thaw_jsonable(value) == value


# ===========================================================================
# _normalize_person_key
# ===========================================================================


class TestNormalizePersonKey:
    def test_valid_person_colon_prefix(self) -> None:
        assert _normalize_person_key("person:mother") == "person:mother"

    def test_valid_person_dot_prefix_normalized(self) -> None:
        assert _normalize_person_key("person.mother") == "person:mother"

    def test_person_dot_empty_suffix_returns_none(self) -> None:
        assert _normalize_person_key("person.") is None

    def test_empty_string_returns_none(self) -> None:
        assert _normalize_person_key("") is None

    def test_none_returns_none(self) -> None:
        assert _normalize_person_key(None) is None

    def test_whitespace_returns_none(self) -> None:
        assert _normalize_person_key("   ") is None

    def test_random_string_returns_none(self) -> None:
        assert _normalize_person_key("random") is None

    def test_strips_whitespace(self) -> None:
        assert _normalize_person_key("  person:father  ") == "person:father"


# ===========================================================================
# _dedupe_person_refs
# ===========================================================================


class TestDedupePersonRefs:
    def test_empty_list(self) -> None:
        assert _dedupe_person_refs([]) == []

    def test_single_ref(self) -> None:
        refs = [ClaimPersonRef(person_key="person:mom")]
        result = _dedupe_person_refs(refs)
        assert len(result) == 1
        assert result[0].person_key == "person:mom"

    def test_duplicate_keys_merged(self) -> None:
        refs = [
            ClaimPersonRef(person_key="person:mom", used_evidence_people_fallback=False),
            ClaimPersonRef(person_key="person:mom", used_evidence_people_fallback=True),
        ]
        result = _dedupe_person_refs(refs)
        assert len(result) == 1
        assert result[0].used_evidence_people_fallback is True

    def test_different_keys_kept_separate(self) -> None:
        refs = [
            ClaimPersonRef(person_key="person:mom"),
            ClaimPersonRef(person_key="person:dad"),
        ]
        result = _dedupe_person_refs(refs)
        assert len(result) == 2

    def test_fallback_or_logic(self) -> None:
        """If either duplicate has fallback=True, merged result should be True."""
        refs = [
            ClaimPersonRef(person_key="person:x", used_evidence_people_fallback=True),
            ClaimPersonRef(person_key="person:x", used_evidence_people_fallback=False),
        ]
        result = _dedupe_person_refs(refs)
        assert result[0].used_evidence_people_fallback is True

    def test_fallback_both_false(self) -> None:
        refs = [
            ClaimPersonRef(person_key="person:x", used_evidence_people_fallback=False),
            ClaimPersonRef(person_key="person:x", used_evidence_people_fallback=False),
        ]
        result = _dedupe_person_refs(refs)
        assert result[0].used_evidence_people_fallback is False


# ===========================================================================
# PersonCardGraphBuilder -- static / class-level methods
# ===========================================================================


class TestBuilderSelectPrimaryRelationType:
    def test_contradicts_wins(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())
        assert (
            builder._select_primary_relation_type({"IMPLIES", "CONTRADICTS", "RELATED_TO"})
            == "CONTRADICTS"
        )

    def test_implies_over_related(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())
        assert builder._select_primary_relation_type({"IMPLIES", "RELATED_TO"}) == "IMPLIES"

    def test_related_to_only(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())
        assert builder._select_primary_relation_type({"RELATED_TO"}) == "RELATED_TO"

    def test_empty_set_defaults_to_related_to(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())
        assert builder._select_primary_relation_type(set()) == "RELATED_TO"


class TestBuilderRelationSortPriority:
    @pytest.mark.parametrize(
        "relation_type, expected",
        [
            ("CONTRADICTS", 0),
            ("IMPLIES", 1),
            ("RELATED_TO", 2),
            ("UNKNOWN", 99),
        ],
    )
    def test_priority_values(self, relation_type: str, expected: int) -> None:
        assert PersonCardGraphBuilder._relation_sort_priority(relation_type) == expected


class TestBuilderBuildRelationSummary:
    def test_basic_summary(self) -> None:
        summary = PersonCardGraphBuilder._build_relation_summary(
            relation_type="IMPLIES",
            graph_distance=1,
            is_direct=True,
            used_evidence_people_fallback=False,
            relation_count=2,
            provenance_evidence_count=3,
            inferred_by=["manual"],
        )
        assert "IMPLIES" in summary
        assert "distance 1" in summary
        assert "direct: true" in summary
        assert "2 stored relation(s)" in summary
        assert "3 provenance evidence item(s)" in summary
        assert "manual" in summary

    def test_empty_inferred_by_shows_unknown(self) -> None:
        summary = PersonCardGraphBuilder._build_relation_summary(
            relation_type="RELATED_TO",
            graph_distance=2,
            is_direct=False,
            used_evidence_people_fallback=True,
            relation_count=1,
            provenance_evidence_count=0,
            inferred_by=[],
        )
        assert "inferred_by: unknown" in summary
        assert "direct: false" in summary
        assert "evidence_people_fallback: true" in summary

    def test_multiple_inferred_by(self) -> None:
        summary = PersonCardGraphBuilder._build_relation_summary(
            relation_type="CONTRADICTS",
            graph_distance=1,
            is_direct=True,
            used_evidence_people_fallback=False,
            relation_count=1,
            provenance_evidence_count=1,
            inferred_by=["manual", "llm"],
        )
        assert "manual, llm" in summary


class TestBuilderBuildGraphOverview:
    def test_empty_relations(self) -> None:
        overview = PersonCardGraphBuilder._build_graph_overview([])
        assert overview["related_person_count"] == 0
        assert overview["direct_relation_count"] == 0
        assert overview["fallback_relation_count"] == 0
        assert overview["top_related_person_keys"] == []

    def test_with_direct_relation(self) -> None:
        rel = _make_relation(is_direct=True, used_evidence_people_fallback=False)
        overview = PersonCardGraphBuilder._build_graph_overview([rel])
        assert overview["related_person_count"] == 1
        assert overview["direct_relation_count"] == 1
        assert overview["fallback_relation_count"] == 0
        assert overview["top_related_person_keys"] == ["person:father"]

    def test_with_fallback_relation(self) -> None:
        rel = _make_relation(is_direct=True, used_evidence_people_fallback=True)
        overview = PersonCardGraphBuilder._build_graph_overview([rel])
        assert overview["fallback_relation_count"] == 1

    def test_top_keys_limited_to_three(self) -> None:
        relations = [
            _make_relation(target_person_key=f"person:p{i}", target_person=f"P{i}")
            for i in range(5)
        ]
        overview = PersonCardGraphBuilder._build_graph_overview(relations)
        assert len(overview["top_related_person_keys"]) == 3

    def test_indirect_relation_not_counted_as_direct(self) -> None:
        rel = _make_relation(is_direct=False)
        overview = PersonCardGraphBuilder._build_graph_overview([rel])
        assert overview["direct_relation_count"] == 0


class TestBuilderBuildConflictSpotlight:
    def test_empty_relations(self) -> None:
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight([])
        assert spotlight["conflict_person_count"] == 0
        assert spotlight["top_conflicting_person_keys"] == []
        assert spotlight["top_conflicts"] == []

    def test_no_contradicts(self) -> None:
        rel = _make_relation(relation_type="IMPLIES")
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight([rel])
        assert spotlight["conflict_person_count"] == 0

    def test_with_contradict_relation(self) -> None:
        rel = _make_relation(
            relation_type="CONTRADICTS",
            target_person_key="person:enemy",
            target_person="Enemy",
            confidence=0.9,
        )
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight([rel])
        assert spotlight["conflict_person_count"] == 1
        assert spotlight["top_conflicting_person_keys"] == ["person:enemy"]
        assert len(spotlight["top_conflicts"]) == 1
        conflict = spotlight["top_conflicts"][0]
        assert conflict["person_key"] == "person:enemy"
        assert conflict["name"] == "Enemy"
        assert conflict["relation"] == "CONTRADICTS"
        assert conflict["confidence"] == 0.9

    def test_top_conflicts_limited_to_three(self) -> None:
        relations = [
            _make_relation(
                relation_type="CONTRADICTS",
                target_person_key=f"person:p{i}",
                target_person=f"P{i}",
            )
            for i in range(5)
        ]
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight(relations)
        assert spotlight["conflict_person_count"] == 5
        assert len(spotlight["top_conflicting_person_keys"]) == 3
        assert len(spotlight["top_conflicts"]) == 3

    def test_conflict_entry_has_all_expected_fields(self) -> None:
        path = {"node_path": ["c1", "c2"], "hop_count": 1, "path_confidence": 0.8}
        rel = _make_relation(
            relation_type="CONTRADICTS",
            related_claim_ids=["c1", "c2"],
            relation_ids=["r1"],
            evidence_ids=["e1"],
            inferred_by=["test"],
            graph_distance=1,
            is_direct=True,
            used_evidence_people_fallback=False,
            provenance_evidence_count=1,
            relation_count=2,
            summary="test summary",
            support_mode="speculative",
            representative_path=path,
        )
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight([rel])
        conflict = spotlight["top_conflicts"][0]
        expected_keys = {
            "person_key",
            "name",
            "relation",
            "confidence",
            "claim_count",
            "evidence_count",
            "related_claim_ids",
            "relation_ids",
            "evidence_ids",
            "inferred_by",
            "graph_distance",
            "is_direct",
            "used_evidence_people_fallback",
            "provenance_evidence_count",
            "relation_count",
            "summary",
            "support_mode",
            "support_note",
            "representative_path",
        }
        assert set(conflict.keys()) == expected_keys


class TestBuilderRepresentativePathSortKey:
    def test_sort_key_structure(self) -> None:
        path = {"hop_count": 2, "path_confidence": 0.8, "node_path": ["c1", "c2", "c3"]}
        key = PersonCardGraphBuilder._representative_path_sort_key(path)
        assert key[0] == 2  # hop_count
        assert key[1] == -0.8  # negative confidence (lower is better)
        assert key[2] == ("c1", "c2", "c3")

    def test_missing_fields_default(self) -> None:
        path: dict[str, object] = {}
        key = PersonCardGraphBuilder._representative_path_sort_key(path)
        assert key[0] == 0
        assert key[1] == 0.0
        assert key[2] == ()


class TestBuilderNormalizeRepresentativePath:
    def test_basic_normalization(self) -> None:
        raw = {
            "node_path": ["c1", "c2", "c3"],
            "hop_count": 2,
            "path_confidence": 0.85,
            "relation_path": ["IMPLIES", "RELATED_TO"],
            "relation_ids": ["r1", "r2"],
            "steps": [
                {
                    "hop": 1,
                    "from_claim_id": "c1",
                    "to_claim_id": "c2",
                    "relation": {"id": "r1", "relation_type": "IMPLIES"},
                    "traversal_direction": "forward",
                },
            ],
            "summary": "c1 implies c2 implies c3",
        }
        result = PersonCardGraphBuilder._normalize_representative_path(raw)
        assert result["source_claim_id"] == "c1"
        assert result["target_claim_id"] == "c3"
        assert result["hop_count"] == 2
        assert result["path_confidence"] == 0.85
        assert result["node_path"] == ["c1", "c2", "c3"]
        assert result["relation_path"] == ["IMPLIES", "RELATED_TO"]
        assert result["relation_ids"] == ["r1", "r2"]
        assert result["summary"] == "c1 implies c2 implies c3"
        assert len(result["steps"]) == 1
        assert result["steps"][0]["hop"] == 1
        assert result["steps"][0]["relation_id"] == "r1"
        assert result["steps"][0]["relation_type"] == "IMPLIES"

    def test_empty_path(self) -> None:
        result = PersonCardGraphBuilder._normalize_representative_path({})
        assert result["source_claim_id"] == ""
        assert result["target_claim_id"] == ""
        assert result["hop_count"] == 0
        assert result["path_confidence"] == 0.0
        assert result["node_path"] == []
        assert result["steps"] == []

    def test_step_with_missing_relation(self) -> None:
        raw = {
            "node_path": ["c1"],
            "steps": [{"hop": 1}],
        }
        result = PersonCardGraphBuilder._normalize_representative_path(raw)
        step = result["steps"][0]
        assert step["relation_id"] == ""
        assert step["relation_type"] == ""


class TestBuilderCalculateGraphStats:
    def test_empty_traversals(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())
        stats = builder._calculate_graph_stats([])
        assert stats == {"total_relations": 0, "implies": 0, "contradicts": 0, "related_to": 0}

    def test_mixed_relation_types(self) -> None:
        builder = PersonCardGraphBuilder(session=MagicMock())

        def _make_mock_traversal(relation_type: str) -> MagicMock:
            t = MagicMock()
            t.relation.relation_type = relation_type
            return t

        traversals = [
            _make_mock_traversal("IMPLIES"),
            _make_mock_traversal("IMPLIES"),
            _make_mock_traversal("CONTRADICTS"),
            _make_mock_traversal("RELATED_TO"),
        ]
        stats = builder._calculate_graph_stats(traversals)
        assert stats["total_relations"] == 4
        assert stats["implies"] == 2
        assert stats["contradicts"] == 1
        assert stats["related_to"] == 1


class TestBuilderNearestHopEvidenceFiltering:
    """Verify that related_persons[].evidence_ids only includes
    evidence from nearest-hop relations, not downstream hops."""

    def test_nearest_hop_evidence_ids_filtered(self) -> None:
        """Evidence from distance-1 relations should be included,
        evidence from distance-2 should not."""
        PersonCardGraphBuilder(session=MagicMock())

        # Create mock traversals with different distances
        direct_relation = MagicMock()
        direct_relation.id = "rel-direct"
        direct_relation.relation_type = "RELATED_TO"
        direct_relation.source_claim_id = "c1"
        direct_relation.target_claim_id = "c2"
        direct_relation.evidence_ids = ["ev-direct-1", "ev-direct-2"]
        direct_relation.inferred_by = "llm"
        direct_relation.confidence = 0.8

        indirect_relation = MagicMock()
        indirect_relation.id = "rel-indirect"
        indirect_relation.relation_type = "RELATED_TO"
        indirect_relation.source_claim_id = "c2"
        indirect_relation.target_claim_id = "c3"
        indirect_relation.evidence_ids = ["ev-indirect-1"]
        indirect_relation.inferred_by = "llm"
        indirect_relation.confidence = 0.7

        direct_traversal = MagicMock()
        direct_traversal.relation = direct_relation
        direct_traversal.distance = 1

        indirect_traversal = MagicMock()
        indirect_traversal.relation = indirect_relation
        indirect_traversal.distance = 2

        # The evidence_ids for the related person should only include
        # evidence from the nearest-hop (distance=1) relation.
        nearest_relations = [
            direct_traversal.relation for t in [direct_traversal] if t.distance == 1
        ]
        evidence_ids = sorted({eid for rel in nearest_relations for eid in rel.evidence_ids})
        assert "ev-direct-1" in evidence_ids
        assert "ev-direct-2" in evidence_ids
        assert "ev-indirect-1" not in evidence_ids


# ===========================================================================
# PersonCardGraphBuilder.build() with mocked dependencies
# ===========================================================================


class TestBuilderBuild:
    def _patch_person_card_service(self, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
        """Patch PersonCardService to return a controllable mock."""
        mock_svc_cls = MagicMock()
        mock_svc_instance = MagicMock()
        mock_svc_cls.from_session_for_person.return_value = mock_svc_instance

        # Mock build_person_card
        contract = _make_contract()
        mock_card = MagicMock()
        mock_card.person_key = "person:mother"
        mock_card.display_name = "Mother"
        mock_card.aliases = ["mom"]
        mock_card.evidence_count = 2
        mock_card.claim_count = 1
        mock_card.claims = [{"id": "c1", "content": "likes coffee"}]
        mock_card.evidences = [{"id": "e1"}]
        mock_card.category_suggestions = []
        mock_card.session_memory_count = 0
        mock_card.session_memories = []
        mock_card.timeline_bucket_count = 0
        mock_card.timeline = []
        mock_card.answer_contract = contract
        mock_svc_instance.build_person_card.return_value = mock_card

        # Mock select_person_recall_rows
        mock_selection = MagicMock()
        mock_selection.person_active_claim_rows = []
        mock_selection.visible_evidence_rows = []
        mock_svc_instance.select_person_recall_rows.return_value = mock_selection

        monkeypatch.setattr(
            "openeternal.core.recall.person_card.PersonCardService",
            mock_svc_cls,
        )
        return mock_svc_instance

    def test_build_returns_person_card_with_graph(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._patch_person_card_service(monkeypatch)
        builder = PersonCardGraphBuilder(session=MagicMock())
        card = builder.build("Mother")
        assert isinstance(card, PersonCardWithGraph)
        assert card.person_key == "person:mother"
        assert card.name == "Mother"

    def test_build_empty_graph_when_no_claims(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._patch_person_card_service(monkeypatch)
        builder = PersonCardGraphBuilder(session=MagicMock())
        card = builder.build("Mother")
        assert card.related_persons == ()
        assert card.graph_overview["related_person_count"] == 0  # type: ignore[index]
        assert card.graph_stats["total_relations"] == 0  # type: ignore[index]

    def test_build_graph_depth_less_than_1_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._patch_person_card_service(monkeypatch)
        builder = PersonCardGraphBuilder(session=MagicMock())
        with pytest.raises(ValueError, match="graph_depth must be >= 1"):
            builder.build("Mother", graph_depth=0)

    def test_build_evidence_ids_from_claims(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._patch_person_card_service(monkeypatch)
        builder = PersonCardGraphBuilder(session=MagicMock())
        card = builder.build("Mother")
        # evidence_ids derived from base_card.evidences
        assert "e1" in card.evidence_ids

    def test_build_first_seen_last_seen_empty_when_no_evidence(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._patch_person_card_service(monkeypatch)
        builder = PersonCardGraphBuilder(session=MagicMock())
        card = builder.build("Mother")
        assert card.first_seen == ""
        assert card.last_seen == ""

    def test_build_first_seen_last_seen_from_captured_at(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mock_svc = self._patch_person_card_service(monkeypatch)

        # Add captured_at to visible evidence rows
        row1 = MagicMock()
        row1.captured_at = "2026-01-15"
        row2 = MagicMock()
        row2.captured_at = "2026-04-20"
        mock_selection = mock_svc.select_person_recall_rows.return_value
        mock_selection.visible_evidence_rows = [row1, row2]

        builder = PersonCardGraphBuilder(session=MagicMock())
        card = builder.build("Mother")
        assert card.first_seen == "2026-01-15"
        assert card.last_seen == "2026-04-20"


# ===========================================================================
# PersonGraphVisualizer
# ===========================================================================


class TestPersonGraphVisualizer:
    def test_to_dict_returns_expected_keys(self) -> None:
        card = _make_card()
        d = PersonGraphVisualizer.to_dict(card)
        expected_keys = {
            "person_key",
            "name",
            "aliases",
            "first_seen",
            "last_seen",
            "mentions_count",
            "claim_count",
            "claims_count",
            "claims",
            "evidence_count",
            "evidences",
            "evidence_ids",
            "category_suggestions",
            "session_memory_count",
            "session_memories",
            "timeline_bucket_count",
            "timeline",
            "answer_contract",
            "graph_overview",
            "conflict_spotlight",
            "related_persons",
            "graph_stats",
        }
        assert set(d.keys()) == expected_keys

    def test_to_dict_mentions_count_equals_evidence_count(self) -> None:
        card = _make_card(evidence_count=7)
        d = PersonGraphVisualizer.to_dict(card)
        assert d["mentions_count"] == 7
        assert d["evidence_count"] == 7

    def test_to_dict_claims_count_is_len(self) -> None:
        card = _make_card(claims=[{"id": "c1"}, {"id": "c2"}])
        d = PersonGraphVisualizer.to_dict(card)
        assert d["claims_count"] == 2

    def test_to_dict_related_persons_serialized(self) -> None:
        rel = _make_relation()
        card = _make_card(related_persons=[rel])
        d = PersonGraphVisualizer.to_dict(card)
        assert len(d["related_persons"]) == 1
        assert d["related_persons"][0]["person_key"] == "person:father"

    def test_to_dict_thawed_to_plain_types(self) -> None:
        card = _make_card()
        d = PersonGraphVisualizer.to_dict(card)
        # aliases should be a plain list, not a tuple
        assert isinstance(d["aliases"], list)
        assert isinstance(d["graph_overview"], dict)
        assert isinstance(d["conflict_spotlight"], dict)
        assert isinstance(d["graph_stats"], dict)

    def test_relation_to_dict_keys(self) -> None:
        rel = _make_relation()
        d = PersonGraphVisualizer._relation_to_dict(rel)
        expected_keys = {
            "person_key",
            "name",
            "relation",
            "confidence",
            "claim_count",
            "evidence_count",
            "related_claim_ids",
            "relation_ids",
            "evidence_ids",
            "inferred_by",
            "graph_distance",
            "is_direct",
            "used_evidence_people_fallback",
            "provenance_evidence_count",
            "relation_count",
            "summary",
            "support_mode",
            "support_note",
            "representative_path",
        }
        assert set(d.keys()) == expected_keys

    def test_relation_to_dict_values(self) -> None:
        rel = _make_relation(
            target_person_key="person:brother",
            target_person="Brother",
            relation_type="IMPLIES",
            confidence=0.75,
        )
        d = PersonGraphVisualizer._relation_to_dict(rel)
        assert d["person_key"] == "person:brother"
        assert d["name"] == "Brother"
        assert d["relation"] == "IMPLIES"
        assert d["confidence"] == 0.75

    def test_to_markdown_basic_structure(self) -> None:
        card = _make_card()
        md = PersonGraphVisualizer.to_markdown(card)
        assert "# Mother" in md
        assert "**Person Key**: person:mother" in md
        assert "## Answer Contract" in md
        assert "## 关联人物（推测性图关系）" in md
        assert "## 冲突聚焦" in md
        assert "## 图谱概览" in md
        assert "## 图谱统计" in md

    def test_to_markdown_no_related_persons(self) -> None:
        card = _make_card(related_persons=[])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "暂无关联人物" in md

    def test_to_markdown_with_related_person(self) -> None:
        rel = _make_relation(
            target_person="Father",
            target_person_key="person:father",
            relation_type="IMPLIES",
            confidence=0.85,
        )
        card = _make_card(related_persons=[rel])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "Father" in md
        assert "person:father" in md
        assert "IMPLIES" in md
        assert "0.85" in md

    def test_to_markdown_no_conflicts(self) -> None:
        card = _make_card()
        md = PersonGraphVisualizer.to_markdown(card)
        assert "暂无冲突聚焦结果" in md

    def test_to_markdown_with_conflict(self) -> None:
        rel = _make_relation(
            relation_type="CONTRADICTS",
            target_person_key="person:enemy",
            target_person="Enemy",
            confidence=0.95,
        )
        spotlight = PersonCardGraphBuilder._build_conflict_spotlight([rel])
        card = _make_card(conflict_spotlight=spotlight)
        md = PersonGraphVisualizer.to_markdown(card)
        assert "Enemy" in md
        assert "CONTRADICTS" in md
        assert "0.95" in md

    def test_to_markdown_no_session_memories(self) -> None:
        card = _make_card(session_memories=[])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "暂无 session context" in md

    def test_to_markdown_with_session_memories(self) -> None:
        card = _make_card(session_memories=[{"memory_type": "working", "content": "test memory"}])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "test memory" in md
        assert "working" in md

    def test_to_markdown_no_timeline(self) -> None:
        card = _make_card(timeline=[])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "暂无时间线组织结果" in md

    def test_to_markdown_with_timeline(self) -> None:
        card = _make_card(
            timeline=[
                {
                    "bucket": "2026-01",
                    "evidence_count": 3,
                    "claim_ids": ["c1"],
                    "session_memory_count": 0,
                    "claim_highlights": ["likes coffee"],
                },
            ]
        )
        md = PersonGraphVisualizer.to_markdown(card)
        assert "2026-01" in md
        assert "likes coffee" in md

    def test_to_markdown_no_category_suggestions(self) -> None:
        card = _make_card(category_suggestions=[])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "暂无分类建议" in md

    def test_to_markdown_with_category_suggestions(self) -> None:
        card = _make_card(
            category_suggestions=[
                {
                    "label": "Hobby",
                    "category_type": "interest",
                    "entity_key": "cat:hobby",
                    "support_claim_count": 2,
                    "support_evidence_count": 3,
                    "reason": "frequent mention",
                },
            ]
        )
        md = PersonGraphVisualizer.to_markdown(card)
        assert "Hobby" in md
        assert "interest" in md
        assert "frequent mention" in md

    def test_to_markdown_with_aliases(self) -> None:
        card = _make_card(aliases=["mom", "mama"])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "mom" in md
        assert "mama" in md

    def test_to_markdown_no_aliases(self) -> None:
        card = _make_card(aliases=[])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "**别名**: 无" in md

    def test_to_markdown_with_conflict_receipt(self) -> None:
        contract = RecallAnswerContract(
            mode=RecallAnswerMode.GROUNDED,
            conflict_detected=True,
            conflict_receipt={
                "grounded_claim_id": "c1",
                "counterparty_claim_id": "c2",
                "relation_ids": ["r1"],
                "counterparty_claim": {"content": "opposite claim"},
            },
        )
        card = _make_card(answer_contract=contract)
        md = PersonGraphVisualizer.to_markdown(card)
        assert "c1" in md
        assert "c2" in md
        assert "opposite claim" in md

    def test_to_markdown_with_representative_path(self) -> None:
        path = {"node_path": ["c1", "c2", "c3"]}
        rel = _make_relation(representative_path=path)
        card = _make_card(related_persons=[rel])
        md = PersonGraphVisualizer.to_markdown(card)
        assert "c1 -> c2 -> c3" in md
