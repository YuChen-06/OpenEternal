"""Regression tests for Claim field completeness.

Every function that constructs a new Claim from an existing one must preserve
memory_level, last_accessed_at, access_count, expires_at, and promoted_from.
This file ensures no regression on the pattern that caused Bug 2
(confidence.py) and the 4 conflict.py sites.
"""

from __future__ import annotations

import dataclasses
from unittest.mock import MagicMock, patch

from openeternal.core.memory.conflict import ConflictResolver
from openeternal.core.memory.model import Claim, ClaimState, ClaimType

# ---------------------------------------------------------------------------
# Constants: the 5 fields that must never be lost
# ---------------------------------------------------------------------------

PRESERVE_FIELDS = (
    "memory_level",
    "last_accessed_at",
    "access_count",
    "expires_at",
    "promoted_from",
)

# Non-default values for the 5 fields (to verify they are actually forwarded)
NON_DEFAULTS = {
    "memory_level": "long_term",
    "last_accessed_at": "2026-05-01T12:00:00Z",
    "access_count": 42,
    "expires_at": "2027-01-01T00:00:00Z",
    "promoted_from": "old-claim-id",
}


def _make_claim(**overrides: object) -> Claim:
    """Create a Claim with non-default values for the 5 preserve fields."""
    defaults: dict[str, object] = {
        "id": "claim-test",
        "claim_type": ClaimType.EVENT.value,
        "entity_key": "user.test",
        "content": "test content",
        "confidence": 0.8,
        "evidence_ids": ("ev-1",),
        "state": ClaimState.ACTIVE.value,
        "created_at": "2026-01-01T00:00:00Z",
        **NON_DEFAULTS,
    }
    defaults.update(overrides)
    return Claim(**defaults)  # type: ignore[arg-type]


def _make_orm_claim(**overrides: object) -> MagicMock:
    """Create a mock ClaimORM with non-default values for the 5 fields."""
    orm = MagicMock()
    defaults: dict[str, object] = {
        "id": "claim-old",
        "claim_type": ClaimType.EVENT.value,
        "entity_key": "user.test",
        "content": "old content",
        "confidence": 0.7,
        "state": ClaimState.ACTIVE.value,
        "evidence_ids": '["ev-1"]',
        "evidence_ids_list.return_value": ["ev-1"],
        "created_at": "2026-01-01T00:00:00Z",
        "superseded_by": None,
        "metadata_json": None,
        "metadata_dict.return_value": {},
        **NON_DEFAULTS,
    }
    defaults.update(overrides)
    for key, val in defaults.items():
        if "." in key:
            obj, method = key.rsplit(".", 1)
            getattr(orm, obj).return_value = val
        else:
            setattr(orm, key, val)
    return orm


# ---------------------------------------------------------------------------
# dataclasses.replace() preserves all fields
# ---------------------------------------------------------------------------


class TestReplacePreservesFields:
    """Verify dataclasses.replace() forwards all Claim fields."""

    def test_replace_preserves_all_fields(self) -> None:
        original = _make_claim()
        replaced = dataclasses.replace(original, confidence=0.9)
        for field in PRESERVE_FIELDS:
            assert getattr(replaced, field) == getattr(original, field), (
                f"dataclasses.replace() lost {field}"
            )

    def test_replace_with_explicit_override(self) -> None:
        original = _make_claim()
        replaced = dataclasses.replace(
            original, memory_level="session", access_count=0
        )
        assert replaced.memory_level == "session"
        assert replaced.access_count == 0
        # Other preserve fields unchanged
        assert replaced.last_accessed_at == original.last_accessed_at
        assert replaced.expires_at == original.expires_at
        assert replaced.promoted_from == original.promoted_from


# ---------------------------------------------------------------------------
# conflict.py: _handle_reinforce
# ---------------------------------------------------------------------------


class TestConflictReinforcePreservesFields:
    def test_reinforce_preserves_fields(self) -> None:
        store = MagicMock()
        store.get_active_by_entity_key.return_value = []
        resolver = ConflictResolver(store)

        old = _make_claim(id="old-1", confidence=0.6)
        new = _make_claim(id="new-1", confidence=0.7)

        # Patch store.insert to capture the claim
        inserted: list[Claim] = []
        store.insert.side_effect = inserted.append

        resolver._handle_reinforce(old, new)

        assert len(inserted) == 1
        result = inserted[0]
        for field in PRESERVE_FIELDS:
            assert getattr(result, field) == getattr(new, field), (
                f"_handle_reinforce lost {field}"
            )


# ---------------------------------------------------------------------------
# conflict.py: _handle_annotate
# ---------------------------------------------------------------------------


class TestConflictAnnotatePreservesFields:
    def test_annotate_preserves_fields(self) -> None:
        store = MagicMock()
        resolver = ConflictResolver(store)

        old = _make_claim(id="old-1")
        new = _make_claim(id="new-1")

        inserted: list[Claim] = []
        store.insert.side_effect = inserted.append

        resolver._handle_annotate(old, new)

        assert len(inserted) == 1
        result = inserted[0]
        for field in PRESERVE_FIELDS:
            assert getattr(result, field) == getattr(new, field), (
                f"_handle_annotate lost {field}"
            )


# ---------------------------------------------------------------------------
# conflict.py: _handle_flag
# ---------------------------------------------------------------------------


class TestConflictFlagPreservesFields:
    def test_flag_preserves_fields(self) -> None:
        store = MagicMock()
        resolver = ConflictResolver(store)

        old = _make_claim(id="old-1")
        new = _make_claim(id="new-1")

        inserted: list[Claim] = []
        store.insert.side_effect = inserted.append

        resolver._handle_flag(old, new)

        assert len(inserted) == 1
        result = inserted[0]
        for field in PRESERVE_FIELDS:
            assert getattr(result, field) == getattr(new, field), (
                f"_handle_flag lost {field}"
            )
        # Verify state changed to FLAGGED
        assert result.state == ClaimState.FLAGGED.value


# ---------------------------------------------------------------------------
# conflict.py: detect_conflict (ORM -> Claim)
# ---------------------------------------------------------------------------


class TestConflictDetectPreservesFields:
    def test_detect_conflict_from_orm_preserves_fields(self) -> None:
        store = MagicMock()
        orm = _make_orm_claim()
        store.get_active_by_entity_key.return_value = [orm]

        resolver = ConflictResolver(store)
        new_claim = _make_claim(id="new-1")

        # Patch _is_contradictory to avoid needing real content
        with patch.object(resolver, "_is_contradictory", return_value=False), patch.object(resolver, "_is_similar", return_value=False):
            result = resolver.detect_conflict(new_claim)

        assert result is not None
        old_claim = result.old_claim
        assert old_claim is not None
        for field in PRESERVE_FIELDS:
            expected = getattr(orm, field)
            actual = getattr(old_claim, field)
            assert actual == expected, (
                f"detect_conflict lost {field}: ORM={expected}, Claim={actual}"
            )


# ---------------------------------------------------------------------------
# confidence.py: adjust_confidence_by_tier (already fixed)
# ---------------------------------------------------------------------------


class TestConfidenceAdjustPreservesFields:
    def test_adjust_confidence_by_tier_preserves_fields(self) -> None:
        from openeternal.core.memory.confidence import (
            ConfidenceFactors,
            EvaluationResult,
            adjust_confidence_by_tier,
        )

        claim = _make_claim()
        evaluation = EvaluationResult(
            confidence=0.85,
            tier="PASS",
            factors=ConfidenceFactors(
                evidence_quality=0.9,
                extraction_confidence=0.8,
                temporal_freshness=0.7,
                consistency_score=0.8,
            ),
            should_reject=False,
        )
        adjusted = adjust_confidence_by_tier(claim, evaluation)
        for field in PRESERVE_FIELDS:
            assert getattr(adjusted, field) == getattr(claim, field), (
                f"adjust_confidence_by_tier lost {field}"
            )


# ---------------------------------------------------------------------------
# memory_gate.py: sanitize_claim (already fixed)
# ---------------------------------------------------------------------------


class TestSanitizeClaimPreservesFields:
    def test_sanitize_preserves_fields(self) -> None:
        from openeternal.core.security.memory_gate import (
            GateDecision,
            GateResult,
            sanitize_claim,
        )

        claim = _make_claim(content="normal content")
        gate_result = GateResult(
            decision=GateDecision.PASS,
            reasons=[],
            reason_codes=[],
            flagged_patterns=[],
            pii_detected=False,
        )
        sanitized = sanitize_claim(claim, gate_result)
        for field in PRESERVE_FIELDS:
            assert getattr(sanitized, field) == getattr(claim, field), (
                f"sanitize_claim lost {field}"
            )
