"""Tests for core/memory/model.py — Claim dataclass and confidence tier logic."""

from __future__ import annotations

import pytest

from openeternal.core.memory.model import (
    Claim,
    ClaimState,
    ClaimType,
    MemoryLevel,
    get_confidence_tier,
)


class TestClaimEnums:
    def test_claim_type_values(self):
        assert ClaimType.EVENT.value == "event"
        assert ClaimType.PREFERENCE.value == "preference"
        assert ClaimType.BOUNDARY.value == "boundary"
        assert ClaimType.OPINION.value == "opinion"
        assert ClaimType.IDENTITY.value == "identity"
        assert ClaimType.RELATION.value == "relation"

    def test_claim_state_values(self):
        assert ClaimState.ACTIVE.value == "active"
        assert ClaimState.SUPERSEDED.value == "superseded"
        assert ClaimState.FLAGGED.value == "flagged"
        assert ClaimState.INCORRECT.value == "incorrect"
        assert ClaimState.OUTDATED.value == "outdated"

    def test_memory_level_values(self):
        assert MemoryLevel.SESSION.value == "session"
        assert MemoryLevel.WORKING.value == "working"
        assert MemoryLevel.LONG_TERM.value == "long_term"


class TestClaimDataclass:
    def _make_claim(self, **kwargs):
        defaults = {
            "id": "test-id-1",
            "claim_type": "event",
            "entity_key": "user.event.test",
            "content": "test content",
            "confidence": 0.8,
            "evidence_ids": ["ev-1"],
        }
        defaults.update(kwargs)
        return Claim(**defaults)

    def test_valid_claim(self):
        c = self._make_claim()
        assert c.id == "test-id-1"
        assert c.state == ClaimState.ACTIVE.value
        assert c.memory_level == "working"
        assert c.access_count == 0

    def test_confidence_at_boundary_zero(self):
        c = self._make_claim(confidence=0.0)
        assert c.confidence == 0.0

    def test_confidence_at_boundary_one(self):
        c = self._make_claim(confidence=1.0)
        assert c.confidence == 1.0

    def test_confidence_below_zero_raises(self):
        with pytest.raises(ValueError, match="confidence must be"):
            self._make_claim(confidence=-0.1)

    def test_confidence_above_one_raises(self):
        with pytest.raises(ValueError, match="confidence must be"):
            self._make_claim(confidence=1.1)

    def test_empty_evidence_ids_raises(self):
        with pytest.raises(ValueError, match="evidence_ids must not be empty"):
            self._make_claim(evidence_ids=[])

    def test_invalid_state_raises(self):
        with pytest.raises(ValueError, match="invalid state"):
            self._make_claim(state="nonexistent")

    def test_all_valid_states_accepted(self):
        for state in ClaimState:
            c = self._make_claim(state=state.value)
            assert c.state == state.value

    def test_frozen_immutable(self):
        c = self._make_claim()
        with pytest.raises(AttributeError):
            c.content = "changed"  # type: ignore[misc]

    def test_optional_fields_default(self):
        c = self._make_claim()
        assert c.superseded_by is None
        assert c.metadata_json is None
        assert c.expires_at is None
        assert c.promoted_from is None
        assert c.last_accessed_at == ""
        assert c.created_at == ""


class TestGetConfidenceTier:
    def test_event_pass(self):
        assert get_confidence_tier("event", 0.8) == "PASS"

    def test_event_review(self):
        assert get_confidence_tier("event", 0.7) == "REVIEW"

    def test_event_reject(self):
        assert get_confidence_tier("event", 0.5) == "REJECT"

    def test_preference_pass(self):
        assert get_confidence_tier("preference", 0.7) == "PASS"

    def test_preference_review(self):
        assert get_confidence_tier("preference", 0.6) == "REVIEW"

    def test_preference_reject(self):
        assert get_confidence_tier("preference", 0.4) == "REJECT"

    def test_boundary_pass_higher_threshold(self):
        assert get_confidence_tier("boundary", 0.89) == "REVIEW"
        assert get_confidence_tier("boundary", 0.9) == "PASS"

    def test_identity_pass(self):
        assert get_confidence_tier("identity", 0.85) == "PASS"

    def test_identity_review(self):
        assert get_confidence_tier("identity", 0.7) == "REVIEW"

    def test_opinion_pass_low_threshold(self):
        assert get_confidence_tier("opinion", 0.6) == "PASS"

    def test_relation_pass(self):
        assert get_confidence_tier("relation", 0.75) == "PASS"

    def test_unknown_type_defaults_to_event(self):
        assert get_confidence_tier("unknown_type", 0.8) == "PASS"
        assert get_confidence_tier("unknown_type", 0.7) == "REVIEW"
        assert get_confidence_tier("unknown_type", 0.5) == "REJECT"

    def test_exact_threshold_values(self):
        assert get_confidence_tier("event", 0.6) == "REVIEW"
        assert get_confidence_tier("event", 0.59) == "REJECT"
