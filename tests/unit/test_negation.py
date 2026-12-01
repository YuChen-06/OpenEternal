"""Direct unit tests for core/memory/negation.py shared utilities."""

from __future__ import annotations

from openeternal.core.memory.negation import (
    BOUNDARY_PREFERENCE_PAIR,
    NEGATION_MARKERS,
    has_negation,
    is_contradictory_by_negation,
    is_type_compatible,
)

# ── has_negation ──────────────────────────────────────────────────────


class TestHasNegation:
    def test_english_not(self) -> None:
        assert has_negation("I do not like this")

    def test_english_dont(self) -> None:
        assert has_negation("I don't agree")

    def test_english_doesnt(self) -> None:
        assert has_negation("He doesn't eat meat")

    def test_english_never(self) -> None:
        assert has_negation("Never been there")

    def test_english_no(self) -> None:
        assert has_negation("No sugar please")

    def test_chinese_bu(self) -> None:
        assert has_negation("我不喜欢这个")

    def test_chinese_meiyou(self) -> None:
        assert has_negation("没有问题")

    def test_chinese_fei_positive_word(self) -> None:
        # "非" removed from NEGATION_MARKERS because 非常/非凡 are positive
        assert not has_negation("非常好")
        assert not has_negation("非常规操作")

    def test_chinese_fei_standalone_not_detected(self) -> None:
        # "非" alone is also not a negation marker (too many false positives)
        assert not has_negation("非会员")

    def test_positive_text(self) -> None:
        assert not has_negation("I love this product")

    def test_empty_string(self) -> None:
        assert not has_negation("")

    def test_case_insensitive(self) -> None:
        assert has_negation("NOT acceptable")
        assert has_negation("NEVER again")

    def test_negation_markers_tuple_not_empty(self) -> None:
        assert len(NEGATION_MARKERS) >= 5


# ── is_contradictory_by_negation ─────────────────────────────────────


class TestIsContradictoryByNegation:
    def test_one_negated_one_positive(self) -> None:
        assert is_contradictory_by_negation("I like cats", "I don't like cats")

    def test_both_positive(self) -> None:
        assert not is_contradictory_by_negation("I like cats", "I love dogs")

    def test_both_negated(self) -> None:
        assert not is_contradictory_by_negation("I don't like cats", "I don't like dogs")

    def test_chinese_contradiction(self) -> None:
        assert is_contradictory_by_negation("喜欢咖啡", "不喜欢咖啡")

    def test_empty_strings(self) -> None:
        assert not is_contradictory_by_negation("", "")

    def test_one_empty_one_negated(self) -> None:
        assert is_contradictory_by_negation("", "not valid")

    def test_symmetric(self) -> None:
        left = "I like this"
        right = "I don't like this"
        forward = is_contradictory_by_negation(left, right)
        reverse = is_contradictory_by_negation(right, left)
        assert forward == reverse


# ── is_type_compatible ────────────────────────────────────────────────


class TestIsTypeCompatible:
    def test_same_type(self) -> None:
        assert is_type_compatible("fact", "fact")
        assert is_type_compatible("preference", "preference")
        assert is_type_compatible("boundary", "boundary")

    def test_boundary_preference_pair(self) -> None:
        assert is_type_compatible("boundary", "preference")
        assert is_type_compatible("preference", "boundary")

    def test_incompatible_cross_type(self) -> None:
        assert not is_type_compatible("fact", "preference")
        assert not is_type_compatible("fact", "boundary")
        assert not is_type_compatible("relation", "fact")

    def test_boundary_preference_pair_constant(self) -> None:
        assert frozenset({"boundary", "preference"}) == BOUNDARY_PREFERENCE_PAIR

    def test_empty_strings(self) -> None:
        assert is_type_compatible("", "")

    def test_relation_type(self) -> None:
        assert is_type_compatible("relation", "relation")
        assert not is_type_compatible("relation", "fact")
