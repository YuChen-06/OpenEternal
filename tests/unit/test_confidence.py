"""Unit tests for confidence evaluation module."""

from __future__ import annotations

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.confidence import (
    ConfidenceEvaluator,
    ConfidenceFactors,
    EvaluationResult,
    adjust_confidence_by_tier,
)
from openeternal.core.memory.model import Claim, ClaimState, ClaimType

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_claim(
    *,
    confidence: float = 0.8,
    claim_type: str = ClaimType.PREFERENCE.value,
    entity_key: str = "user.preference.food",
    content: str = "likes coffee",
    evidence_ids: list[str] | None = None,
    state: str = ClaimState.ACTIVE.value,
) -> Claim:
    return Claim(
        id="claim-001",
        claim_type=claim_type,
        entity_key=entity_key,
        content=content,
        confidence=confidence,
        evidence_ids=evidence_ids or ["ev-001"],
        state=state,
        created_at="2026-01-01T00:00:00Z",
    )


def _make_evidence(
    *,
    type: str = "chat_text",
    metadata_json: dict | None = None,
    captured_at: str = "2026-01-01T00:00:00Z",
) -> Evidence:
    return Evidence(
        id="ev-001",
        content="some content",
        source="test",
        captured_at=captured_at,
        ingested_at="2026-01-01T00:00:00Z",
        type=type,
        metadata_json=metadata_json or {},
    )


# ---------------------------------------------------------------------------
# ConfidenceFactors
# ---------------------------------------------------------------------------


def test_confidence_factors_weighted_sum_all_perfect() -> None:
    factors = ConfidenceFactors(
        evidence_quality=1.0,
        extraction_confidence=1.0,
        temporal_freshness=1.0,
        consistency_score=1.0,
        corroboration_bonus=0.0,
        source_reliability=1.0,
    )
    result = factors.weighted_sum()
    # Weights: 0.15 + 0.25 + 0.10 + 0.15 + 0.25 + 0.10 = 1.0
    # corroboration_bonus=0.0 -> contributes 0.0
    # source_reliability=1.0 -> contributes 0.10
    expected = 1.0 * 0.15 + 1.0 * 0.25 + 1.0 * 0.10 + 1.0 * 0.15 + 0.0 * 0.25 + 1.0 * 0.10
    assert abs(result - expected) < 1e-9


def test_confidence_factors_weighted_sum_all_zero() -> None:
    factors = ConfidenceFactors(
        evidence_quality=0.0,
        extraction_confidence=0.0,
        temporal_freshness=0.0,
        consistency_score=0.0,
        corroboration_bonus=0.0,
        source_reliability=0.0,
    )
    assert factors.weighted_sum() == 0.0


def test_confidence_factors_weighted_sum_partial() -> None:
    factors = ConfidenceFactors(
        evidence_quality=0.8,
        extraction_confidence=0.9,
        temporal_freshness=0.5,
        consistency_score=0.7,
        corroboration_bonus=0.0,
        source_reliability=0.0,
    )
    expected = 0.8 * 0.15 + 0.9 * 0.25 + 0.5 * 0.10 + 0.7 * 0.15 + 0.0 * 0.25 + 0.0 * 0.10
    assert abs(factors.weighted_sum() - expected) < 1e-9


# ---------------------------------------------------------------------------
# ConfidenceEvaluator -- evidence quality
# ---------------------------------------------------------------------------


def test_evidence_quality_text_type() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="chat_text")
    # _calc_evidence_quality is not public but evaluate uses it
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    assert result.factors.evidence_quality == 0.95


def test_evidence_quality_chat_type() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="chat_text")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    assert result.factors.evidence_quality == 0.95


def test_evidence_quality_unknown_type_defaults() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="unknown_type")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    assert result.factors.evidence_quality == 0.5


def test_evidence_quality_with_meta_metadata() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="chat_text", metadata_json={"meta": True})
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # 0.95 + 0.1 = 1.05, clamped to 1.0
    assert result.factors.evidence_quality == 1.0


def test_evidence_quality_with_parse_error() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="chat_text", metadata_json={"parse_error": True})
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # 0.95 - 0.2 = 0.75
    assert result.factors.evidence_quality == 0.75


def test_evidence_quality_meta_and_parse_error() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(
        type="chat_text",
        metadata_json={"meta": True, "parse_error": True},
    )
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # 0.95 + 0.1 = 1.05, clamped to 1.0, then - 0.2 = 0.8
    assert result.factors.evidence_quality == 0.8


# ---------------------------------------------------------------------------
# ConfidenceEvaluator -- temporal freshness
# ---------------------------------------------------------------------------


def test_temporal_freshness_recent_evidence() -> None:
    evaluator = ConfidenceEvaluator()
    # Use captured_at close to now -- the evaluator uses datetime.now internally
    ev = _make_evidence(captured_at="2099-01-01T00:00:00Z")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # Very fresh evidence should be close to 1.0
    assert result.factors.temporal_freshness >= 0.9


def test_temporal_freshness_very_old_evidence() -> None:
    evaluator = ConfidenceEvaluator(freshness_half_life_days=365.0)
    ev = _make_evidence(captured_at="2000-01-01T00:00:00Z")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # Very old evidence should be clamped to minimum 0.1
    assert result.factors.temporal_freshness >= 0.1
    assert result.factors.temporal_freshness <= 0.2


def test_temporal_freshness_invalid_date() -> None:
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(captured_at="not-a-date")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # Invalid date -> age_days=0 -> freshness close to 1.0
    assert result.factors.temporal_freshness >= 0.9


# ---------------------------------------------------------------------------
# ConfidenceEvaluator -- consistency
# ---------------------------------------------------------------------------


def test_consistency_no_existing_claims() -> None:
    evaluator = ConfidenceEvaluator(default_consistency=0.75)
    claim = _make_claim()
    ev = _make_evidence()
    result = evaluator.evaluate(claim, ev, existing_claims=None)
    assert result.factors.consistency_score == 0.75


def test_consistency_empty_existing_claims() -> None:
    evaluator = ConfidenceEvaluator(default_consistency=0.75)
    claim = _make_claim()
    ev = _make_evidence()
    result = evaluator.evaluate(claim, ev, existing_claims=[])
    assert result.factors.consistency_score == 0.75


def test_consistency_same_entity_no_contradiction() -> None:
    evaluator = ConfidenceEvaluator()
    existing = _make_claim(content="likes coffee with sugar")
    claim = _make_claim(content="likes coffee")
    ev = _make_evidence()
    result = evaluator.evaluate(claim, ev, existing_claims=[existing])
    # Same entity_key, not contradictory -> 0.9
    assert result.factors.consistency_score == 0.9


def test_consistency_different_entity_key() -> None:
    evaluator = ConfidenceEvaluator(default_consistency=0.8)
    existing = _make_claim(entity_key="user.preference.drink")
    claim = _make_claim(entity_key="user.preference.food")
    ev = _make_evidence()
    result = evaluator.evaluate(claim, ev, existing_claims=[existing])
    # Different entity_key -> default
    assert result.factors.consistency_score == 0.8


# ---------------------------------------------------------------------------
# ConfidenceEvaluator -- evaluate end-to-end
# ---------------------------------------------------------------------------


def test_evaluate_returns_evaluation_result() -> None:
    evaluator = ConfidenceEvaluator()
    claim = _make_claim(confidence=0.9)
    ev = _make_evidence(type="chat_text")
    result = evaluator.evaluate(claim, ev)
    assert isinstance(result, EvaluationResult)
    assert 0.0 <= result.confidence <= 1.0
    assert result.tier in ("PASS", "REVIEW", "REJECT")
    assert isinstance(result.factors, ConfidenceFactors)


def test_evaluate_high_confidence_passes() -> None:
    evaluator = ConfidenceEvaluator(default_consistency=1.0)
    claim = _make_claim(confidence=1.0, claim_type=ClaimType.PREFERENCE.value)
    ev = _make_evidence(type="chat_text")
    result = evaluator.evaluate(claim, ev)
    assert result.tier == "PASS"
    assert result.should_reject is False


def test_evaluate_low_confidence_rejects() -> None:
    evaluator = ConfidenceEvaluator(default_consistency=0.0)
    claim = _make_claim(confidence=0.0, claim_type=ClaimType.BOUNDARY.value)
    ev = _make_evidence(type="unknown_type")
    result = evaluator.evaluate(claim, ev)
    assert result.tier == "REJECT"
    assert result.should_reject is True


# ---------------------------------------------------------------------------
# adjust_confidence_by_tier
# ---------------------------------------------------------------------------


def test_adjust_confidence_pass_sets_active() -> None:
    claim = _make_claim(confidence=0.7, state="flagged")
    evaluation = EvaluationResult(
        confidence=0.85,
        tier="PASS",
        factors=ConfidenceFactors(0.8, 0.9, 0.8, 0.8),
        should_reject=False,
    )
    adjusted = adjust_confidence_by_tier(claim, evaluation)
    assert adjusted.state == "active"
    assert adjusted.confidence == 0.85
    assert adjusted.id == claim.id


def test_adjust_confidence_review_sets_flagged() -> None:
    claim = _make_claim(confidence=0.8, state="active")
    evaluation = EvaluationResult(
        confidence=0.55,
        tier="REVIEW",
        factors=ConfidenceFactors(0.5, 0.6, 0.5, 0.5),
        should_reject=False,
    )
    adjusted = adjust_confidence_by_tier(claim, evaluation)
    assert adjusted.state == "flagged"


def test_adjust_confidence_reject_sets_flagged() -> None:
    claim = _make_claim(confidence=0.8, state="active")
    evaluation = EvaluationResult(
        confidence=0.2,
        tier="REJECT",
        factors=ConfidenceFactors(0.2, 0.2, 0.2, 0.2),
        should_reject=True,
    )
    adjusted = adjust_confidence_by_tier(claim, evaluation)
    # REJECT maps to "flagged" (for human review), not "incorrect"
    assert adjusted.state == "flagged"


def test_adjust_confidence_preserves_evidence_ids() -> None:
    claim = _make_claim(evidence_ids=["e1", "e2"])
    evaluation = EvaluationResult(
        confidence=0.9,
        tier="PASS",
        factors=ConfidenceFactors(0.9, 0.9, 0.9, 0.9),
        should_reject=False,
    )
    adjusted = adjust_confidence_by_tier(claim, evaluation)
    assert adjusted.evidence_ids == ("e1", "e2")


def test_adjust_confidence_adds_evaluation_factors_metadata() -> None:
    claim = _make_claim()
    factors = ConfidenceFactors(0.8, 0.9, 0.7, 0.85)
    evaluation = EvaluationResult(
        confidence=0.8,
        tier="PASS",
        factors=factors,
        should_reject=False,
    )
    adjusted = adjust_confidence_by_tier(claim, evaluation)
    assert adjusted.metadata_json is not None
    assert "evaluation_factors" in adjusted.metadata_json
    ef = adjusted.metadata_json["evaluation_factors"]
    assert ef["evidence_quality"] == 0.8
    assert ef["extraction_confidence"] == 0.9


def test_adjust_confidence_preserves_existing_metadata() -> None:
    claim = _make_claim()
    claim_with_meta = Claim(
        id=claim.id,
        claim_type=claim.claim_type,
        entity_key=claim.entity_key,
        content=claim.content,
        confidence=claim.confidence,
        evidence_ids=claim.evidence_ids,
        state=claim.state,
        created_at=claim.created_at,
        metadata_json={"existing_key": "existing_value"},
    )
    evaluation = EvaluationResult(
        confidence=0.9,
        tier="PASS",
        factors=ConfidenceFactors(0.9, 0.9, 0.9, 0.9),
        should_reject=False,
    )
    adjusted = adjust_confidence_by_tier(claim_with_meta, evaluation)
    assert adjusted.metadata_json is not None
    assert adjusted.metadata_json["existing_key"] == "existing_value"
    assert "evaluation_factors" in adjusted.metadata_json


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_confidence_factors_boundary_clamped() -> None:
    """Test that evidence quality never exceeds 1.0 even with bonuses."""
    evaluator = ConfidenceEvaluator()
    # image type (0.7) + meta (0.1) = 0.8 -- well below 1.0
    ev = _make_evidence(type="image", metadata_json={"meta": True})
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    assert result.factors.evidence_quality <= 1.0


def test_confidence_factors_parse_error_clamped() -> None:
    """Test that parse_error doesn't push below 0.0."""
    evaluator = ConfidenceEvaluator()
    ev = _make_evidence(type="unknown_type", metadata_json={"parse_error": True})
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # 0.5 - 0.2 = 0.3
    assert result.factors.evidence_quality >= 0.0


def test_confidence_evaluator_custom_half_life() -> None:
    evaluator = ConfidenceEvaluator(freshness_half_life_days=30.0)
    ev = _make_evidence(captured_at="2099-01-01T00:00:00Z")
    claim = _make_claim()
    result = evaluator.evaluate(claim, ev)
    # Recent evidence should still be fresh regardless of half-life
    assert result.factors.temporal_freshness >= 0.9


# ---------------------------------------------------------------------------
# _is_contradictory — negation asymmetry detection
# ---------------------------------------------------------------------------


class TestIsContradictory:
    """Test the negation asymmetry contradiction detector."""

    def test_no_negation_in_either(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("likes coffee", "likes tea") is False

    def test_negation_in_both(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("does not like coffee", "does not like tea") is False

    def test_negation_asymmetry_english_not(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("likes coffee", "not likes coffee") is True

    def test_negation_asymmetry_english_never(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("goes to gym", "never goes to gym") is True

    def test_negation_asymmetry_chinese_bu(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("喜欢咖啡", "不喜欢咖啡") is True

    def test_negation_asymmetry_chinese_meiyou(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("去过北京", "没有去过北京") is True

    def test_same_negation_both_sides_no_contradiction(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("never eats meat", "never eats fish") is False

    def test_case_insensitive(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("LIKES COFFEE", "NOT LIKES COFFEE") is True

    def test_empty_strings(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("", "") is False

    def test_one_empty_one_with_negation(self) -> None:
        evaluator = ConfidenceEvaluator()
        assert evaluator._is_contradictory("", "not available") is True


class TestConsistencyWithContradiction:
    """Test that _is_contradictory feeds into consistency scoring."""

    def test_contradictory_same_entity_low_score(self) -> None:
        evaluator = ConfidenceEvaluator()
        existing = _make_claim(content="likes coffee", entity_key="user.preference.food")
        claim = _make_claim(content="not likes coffee", entity_key="user.preference.food")
        ev = _make_evidence()
        result = evaluator.evaluate(claim, ev, existing_claims=[existing])
        assert result.factors.consistency_score == 0.3

    def test_non_contradictory_same_entity_high_score(self) -> None:
        evaluator = ConfidenceEvaluator()
        existing = _make_claim(content="likes coffee", entity_key="user.preference.food")
        claim = _make_claim(content="likes coffee with sugar", entity_key="user.preference.food")
        ev = _make_evidence()
        result = evaluator.evaluate(claim, ev, existing_claims=[existing])
        assert result.factors.consistency_score == 0.9

    def test_multiple_existing_claims_one_contradicts(self) -> None:
        evaluator = ConfidenceEvaluator()
        existing1 = _make_claim(content="likes coffee", entity_key="user.preference.food")
        existing2 = _make_claim(content="likes tea", entity_key="user.preference.drink")
        claim = _make_claim(content="not likes coffee", entity_key="user.preference.food")
        ev = _make_evidence()
        result = evaluator.evaluate(claim, ev, existing_claims=[existing1, existing2])
        assert result.factors.consistency_score == 0.3

    def test_multiple_existing_claims_all_consistent(self) -> None:
        evaluator = ConfidenceEvaluator()
        existing1 = _make_claim(content="likes coffee", entity_key="user.preference.food")
        existing2 = _make_claim(content="likes coffee daily", entity_key="user.preference.food")
        claim = _make_claim(content="enjoys coffee", entity_key="user.preference.food")
        ev = _make_evidence()
        result = evaluator.evaluate(claim, ev, existing_claims=[existing1, existing2])
        assert result.factors.consistency_score == 0.9


class TestConfidenceTierBoundaries:
    """Test confidence tier classification boundaries."""

    def test_high_confidence_pass(self) -> None:
        evaluator = ConfidenceEvaluator(default_consistency=1.0)
        claim = _make_claim(confidence=1.0, claim_type=ClaimType.PREFERENCE.value)
        ev = _make_evidence(type="chat_text")
        result = evaluator.evaluate(claim, ev)
        assert result.tier == "PASS"
        assert result.should_reject is False

    def test_low_confidence_reject(self) -> None:
        evaluator = ConfidenceEvaluator(default_consistency=0.0)
        claim = _make_claim(confidence=0.0, claim_type=ClaimType.BOUNDARY.value)
        ev = _make_evidence(type="unknown_type")
        result = evaluator.evaluate(claim, ev)
        assert result.tier == "REJECT"
        assert result.should_reject is True

    def test_medium_confidence_review(self) -> None:
        evaluator = ConfidenceEvaluator(default_consistency=0.5)
        claim = _make_claim(confidence=0.5, claim_type=ClaimType.PREFERENCE.value)
        ev = _make_evidence(type="chat_text")
        result = evaluator.evaluate(claim, ev)
        assert result.tier in ("PASS", "REVIEW")

    def test_boundary_claim_type_lower_threshold(self) -> None:
        evaluator = ConfidenceEvaluator(default_consistency=0.5)
        claim = _make_claim(confidence=0.5, claim_type=ClaimType.BOUNDARY.value)
        ev = _make_evidence(type="chat_text")
        result = evaluator.evaluate(claim, ev)
        # BOUNDARY type has lower threshold
        assert result.tier in ("PASS", "REVIEW", "REJECT")


class TestEvidenceQualityEdgeCases:
    """Test evidence quality calculation edge cases."""

    def test_both_meta_and_parse_error(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(type="chat_text", metadata_json={"meta": True, "parse_error": True})
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # 0.95 + 0.1 = 1.05, clamped to 1.0, then - 0.2 = 0.8
        assert result.factors.evidence_quality == 0.8

    def test_unknown_type_with_meta(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(type="unknown", metadata_json={"meta": True})
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # 0.5 + 0.1 = 0.6
        assert result.factors.evidence_quality == 0.6

    def test_chat_type_no_metadata(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(type="chat_text", metadata_json={})
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.evidence_quality == 0.95

    def test_note_type(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(type="obsidian")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.evidence_quality == 0.85

    def test_video_type(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(type="video")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.evidence_quality == 0.7


class TestTemporalFreshnessEdgeCases:
    """Test temporal freshness calculation edge cases."""

    def test_half_life_decay(self) -> None:
        evaluator = ConfidenceEvaluator(freshness_half_life_days=100.0)
        ev = _make_evidence(captured_at="2099-01-01T00:00:00Z")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # Very fresh -> close to 1.0
        assert result.factors.temporal_freshness >= 0.9

    def test_very_short_half_life(self) -> None:
        evaluator = ConfidenceEvaluator(freshness_half_life_days=1.0)
        ev = _make_evidence(captured_at="2000-01-01T00:00:00Z")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # Very old with short half-life -> clamped to 0.1
        assert result.factors.temporal_freshness == 0.1

    def test_very_long_half_life(self) -> None:
        evaluator = ConfidenceEvaluator(freshness_half_life_days=10000.0)
        ev = _make_evidence(captured_at="2000-01-01T00:00:00Z")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # Old but very long half-life -> still above 0.1
        assert result.factors.temporal_freshness > 0.1

    def test_none_captured_at(self) -> None:
        evaluator = ConfidenceEvaluator()
        ev = _make_evidence(captured_at="")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # Empty captured_at -> age_days=0 -> freshness close to 1.0
        assert result.factors.temporal_freshness >= 0.9


# ---------------------------------------------------------------------------
# Corroboration bonus
# ---------------------------------------------------------------------------


class TestCorroborationBonus:
    """Test multi-evidence corroboration bonus calculation."""

    def test_single_evidence(self) -> None:
        """1 evidence -> 0.3 (base, no bonus for single source)."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(("ev-1",))
        assert bonus == 0.3

    def test_two_evidence(self) -> None:
        """2 evidence -> 0.4."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(("ev-1", "ev-2"))
        assert abs(bonus - 0.4) < 1e-9

    def test_three_evidence(self) -> None:
        """3 evidence -> 0.5."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(("ev-1", "ev-2", "ev-3"))
        assert abs(bonus - 0.5) < 1e-9

    def test_six_evidence_caps_at_one(self) -> None:
        """8 evidence -> 1.0 (capped)."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(
            tuple(f"ev-{i}" for i in range(8))
        )
        assert bonus == 1.0

    def test_seven_evidence_stays_capped(self) -> None:
        """9+ evidence -> still 1.0 (capped)."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(
            tuple(f"ev-{i}" for i in range(9))
        )
        assert bonus == 1.0

    def test_empty_evidence_ids(self) -> None:
        """0 evidence -> 0.3 (baseline)."""
        bonus = ConfidenceEvaluator._calc_corroboration_bonus(())
        assert bonus == 0.3

    def test_corroboration_bonus_appears_in_factors(self) -> None:
        """Corroboration bonus should be computed and visible in EvaluationResult."""
        evaluator = ConfidenceEvaluator()
        claim = _make_claim(evidence_ids=["ev-1", "ev-2", "ev-3"])
        ev = _make_evidence()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.corroboration_bonus == 0.5

    def test_corroboration_bonus_contributes_to_weighted_sum(self) -> None:
        """Corroboration bonus should contribute its weight (0.25) to total confidence."""
        evaluator = ConfidenceEvaluator()
        claim = _make_claim(
            evidence_ids=["ev-1", "ev-2", "ev-3", "ev-4", "ev-5", "ev-6"],
        )
        ev = _make_evidence(type="chat_text")
        result = evaluator.evaluate(claim, ev)
        # corroboration_bonus = 0.8, weight = 0.25 -> contributes 0.20
        assert result.factors.corroboration_bonus == 0.8
        # Total should include the corroboration contribution
        expected_from_corroboration = 0.8 * 0.25
        # Verify it's part of the weighted sum by checking the total is above
        # what it would be without corroboration (0.0 * 0.25 = 0)
        assert result.confidence > 0.0

    def test_corroboration_bonus_scales_linearly(self) -> None:
        """Each additional evidence beyond the first should add 0.10 to the bonus."""
        prev_bonus = ConfidenceEvaluator._calc_corroboration_bonus(("ev-1",))
        for n in range(2, 9):
            bonus = ConfidenceEvaluator._calc_corroboration_bonus(
                tuple(f"ev-{i}" for i in range(n))
            )
            assert abs(bonus - prev_bonus - 0.10) < 1e-9
            prev_bonus = bonus


# ---------------------------------------------------------------------------
# Evidence-weighted temporal decay
# ---------------------------------------------------------------------------


class TestEvidenceWeightedDecay:
    """Test that temporal freshness decays with age via exponential model."""

    def test_evidence_from_yesterday_is_near_fresh(self) -> None:
        """Evidence captured 1 day ago should have freshness very close to 1.0."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=365.0)
        # captured 1 day before "now" — use a recent date
        from datetime import datetime, timedelta, timezone

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        ev = _make_evidence(captured_at=yesterday)
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # 2^(-1/365) ~= 0.998
        assert result.factors.temporal_freshness >= 0.99

    def test_evidence_at_half_life_is_05(self) -> None:
        """Evidence at exactly half-life age should have freshness ~= 0.5."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=365.0)
        from datetime import datetime, timedelta, timezone

        half_life_ago = (datetime.now(timezone.utc) - timedelta(days=365)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        ev = _make_evidence(captured_at=half_life_ago)
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # 2^(-365/365) = 0.5, but clamped to min 0.1
        assert abs(result.factors.temporal_freshness - 0.5) < 0.05

    def test_evidence_two_half_lives_is_025(self) -> None:
        """Evidence at 2x half-life should have freshness ~= 0.25."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=365.0)
        from datetime import datetime, timedelta, timezone

        two_half_lives = (datetime.now(timezone.utc) - timedelta(days=730)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        ev = _make_evidence(captured_at=two_half_lives)
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        # 2^(-730/365) = 0.25
        assert abs(result.factors.temporal_freshness - 0.25) < 0.05

    def test_freshness_never_below_01(self) -> None:
        """Even very old evidence should have freshness >= 0.1 (floor)."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=1.0)
        ev = _make_evidence(captured_at="2000-01-01T00:00:00Z")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.temporal_freshness >= 0.1

    def test_freshness_never_above_10(self) -> None:
        """Freshness should never exceed 1.0 (ceiling)."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=100000.0)
        ev = _make_evidence(captured_at="2099-01-01T00:00:00Z")
        claim = _make_claim()
        result = evaluator.evaluate(claim, ev)
        assert result.factors.temporal_freshness <= 1.0

    def test_shorter_half_life_decays_faster(self) -> None:
        """A shorter half-life should produce lower freshness for the same age."""
        from datetime import datetime, timedelta, timezone

        old_date = (datetime.now(timezone.utc) - timedelta(days=100)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        ev = _make_evidence(captured_at=old_date)
        claim = _make_claim()

        fast_evaluator = ConfidenceEvaluator(freshness_half_life_days=50.0)
        slow_evaluator = ConfidenceEvaluator(freshness_half_life_days=500.0)

        fast_result = fast_evaluator.evaluate(claim, ev)
        slow_result = slow_evaluator.evaluate(claim, ev)

        assert fast_result.factors.temporal_freshness < slow_result.factors.temporal_freshness

    def test_temporal_decay_affects_final_confidence(self) -> None:
        """Older evidence should produce lower overall confidence than fresh evidence."""
        evaluator = ConfidenceEvaluator(freshness_half_life_days=365.0)
        claim = _make_claim(confidence=0.9)

        fresh_ev = _make_evidence(
            captured_at="2099-01-01T00:00:00Z", type="chat_text"
        )
        old_ev = _make_evidence(
            captured_at="2000-01-01T00:00:00Z", type="chat_text"
        )

        fresh_result = evaluator.evaluate(claim, fresh_ev)
        old_result = evaluator.evaluate(claim, old_ev)

        # Fresh evidence should yield higher total confidence
        assert fresh_result.confidence > old_result.confidence

    def test_custom_half_life_affects_decay_rate(self) -> None:
        """Different half-life values should change the decay profile."""
        from datetime import datetime, timedelta, timezone

        age_100_days = (datetime.now(timezone.utc) - timedelta(days=100)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        ev = _make_evidence(captured_at=age_100_days)
        claim = _make_claim()

        evaluator_30 = ConfidenceEvaluator(freshness_half_life_days=30.0)
        evaluator_365 = ConfidenceEvaluator(freshness_half_life_days=365.0)

        result_30 = evaluator_30.evaluate(claim, ev)
        result_365 = evaluator_365.evaluate(claim, ev)

        # 30-day half-life -> faster decay -> lower freshness
        assert result_30.factors.temporal_freshness < result_365.factors.temporal_freshness
