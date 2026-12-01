"""Unit tests for MemoryTrackingService."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

from openeternal.core.memory.multi_level import PromotionDecisionBasis
from openeternal.core.recall.memory_tracking import MemoryTrackingService

# ---------------------------------------------------------------------------
# Stub row types for testing
# ---------------------------------------------------------------------------


@dataclass
class FakeClaimRow:
    id: str
    memory_level: str = "working"
    state: str = "active"
    confidence: float = 0.9
    access_count: int = 0
    created_at: str = "2026-01-01T00:00:00Z"
    last_accessed_at: str | None = None
    promoted_from: str | None = None

    def evidence_ids_list(self) -> list[str]:
        return []


@dataclass
class FakeSessionMemoryRow:
    id: str
    session_id: str
    user_id: str
    content: str
    memory_type: str = "context"
    created_at: str = "2026-05-01T10:00:00Z"
    expires_at: str | None = None


@dataclass
class FakeMemoryLevelChangeResult:
    found: bool = True
    changed: bool = False
    previous_level: str | None = None
    current_level: str | None = None


@dataclass
class FakeMemoryInspectResult:
    claim_id: str = ""
    current_level: str = "working"
    state: str = "active"
    eligible_actions: list[str] = field(default_factory=list)
    actions: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "current_level": self.current_level,
            "state": self.state,
            "eligible_actions": list(self.eligible_actions),
            "actions": {},
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_service(
    *,
    claim_store: Any = None,
    session_memory_store: Any = None,
    memory_manager: Any = None,
) -> MemoryTrackingService:
    return MemoryTrackingService(
        claim_store=claim_store,
        session_memory_store=session_memory_store,
        memory_manager=memory_manager,
    )


def _mock_claim_store(
    *,
    update_access_stats_return: bool = True,
    set_memory_level_return: Any = None,
) -> MagicMock:
    store = MagicMock()
    store.update_access_stats.return_value = update_access_stats_return
    result = set_memory_level_return or FakeMemoryLevelChangeResult(
        found=True, changed=False, previous_level="working", current_level="working"
    )
    store.set_memory_level.return_value = result
    return store


def _default_promotion_basis() -> PromotionDecisionBasis:
    """Return a real PromotionDecisionBasis for auto-promote tests."""
    return PromotionDecisionBasis(
        matched_on="access_count",
        access_count=10,
        promote_after_accesses=5,
        days_since_created=10,
        promote_after_days=7,
        confidence=0.9,
        min_confidence_for_promote=0.7,
    )


def _mock_memory_manager(
    *,
    get_next_level_return: str | None = None,
    evaluate_promotion_basis_return: Any = "sentinel",
    evaluate_demotion_basis_return: Any = None,
    inspect_claim_return: Any = None,
) -> MagicMock:
    mgr = MagicMock()
    mgr.get_next_level.return_value = get_next_level_return
    if evaluate_promotion_basis_return == "sentinel":
        mgr.evaluate_promotion_basis.return_value = _default_promotion_basis()
    else:
        mgr.evaluate_promotion_basis.return_value = evaluate_promotion_basis_return
    mgr.evaluate_demotion_basis.return_value = evaluate_demotion_basis_return
    inspect = inspect_claim_return or FakeMemoryInspectResult()
    mgr.inspect_claim.return_value = inspect
    return mgr


# ---------------------------------------------------------------------------
# record_recall_accesses
# ---------------------------------------------------------------------------


def test_record_recall_accesses_returns_claims_unchanged_when_tracking_off() -> None:
    """When track_access=False, claims pass through unchanged."""
    service = _make_service(claim_store=_mock_claim_store())
    claims = [{"id": "c1", "content": "hello"}]
    result = service.record_recall_accesses(
        claims,
        {},
        track_access=False,
        allowed_levels={"working"},
    )
    assert result == claims


def test_record_recall_accesses_returns_claims_unchanged_when_no_store() -> None:
    """When claim_store is None, claims pass through unchanged."""
    service = _make_service(claim_store=None)
    claims = [{"id": "c1", "content": "hello"}]
    result = service.record_recall_accesses(
        claims,
        {},
        track_access=True,
        allowed_levels={"working"},
    )
    assert result == claims


def test_record_recall_accesses_updates_access_count() -> None:
    """Access count is incremented and last_accessed_at is set."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager()
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", access_count=2)
    claims = [{"id": "c1", "access_count": 2}]
    result = service.record_recall_accesses(
        claims,
        {"c1": row},
        track_access=True,
        allowed_levels={"working"},
    )
    assert len(result) == 1
    assert result[0]["access_count"] == 3
    assert "last_accessed_at" in result[0]
    store.update_access_stats.assert_called_once()


def test_record_recall_accesses_filters_by_allowed_levels() -> None:
    """Claims whose final level is not in allowed_levels are excluded."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager()
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="long_term")
    claims = [{"id": "c1", "memory_level": "long_term"}]
    result = service.record_recall_accesses(
        claims,
        {"c1": row},
        track_access=True,
        allowed_levels={"working", "session"},
    )
    assert result == []


def test_record_recall_accesses_skips_claim_without_id() -> None:
    """Claims without a valid string id are skipped."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager()
    service = _make_service(claim_store=store, memory_manager=mgr)

    claims = [{"content": "no id"}]
    result = service.record_recall_accesses(
        claims,
        {},
        track_access=True,
        allowed_levels={"working"},
    )
    assert result == []
    store.update_access_stats.assert_not_called()


# ---------------------------------------------------------------------------
# _maybe_auto_promote
# ---------------------------------------------------------------------------


def test_auto_promote_returns_none_when_no_store() -> None:
    """No auto-promotion when claim_store is None."""
    service = _make_service(claim_store=None)
    row = FakeClaimRow(id="c1")
    result = service._maybe_auto_promote(row)
    assert result is None


def test_auto_promote_returns_none_when_no_next_level() -> None:
    """No auto-promotion when at max level."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager(get_next_level_return=None)
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="long_term")
    result = service._maybe_auto_promote(row)
    assert result is None


def test_auto_promote_returns_none_when_no_promotion_basis() -> None:
    """No auto-promotion when promotion basis is None."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager(evaluate_promotion_basis_return=None)
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="working")
    result = service._maybe_auto_promote(row)
    assert result is None


def test_auto_promote_skips_when_demote_eligible() -> None:
    """No auto-promotion when claim is also demote-eligible (ambiguous)."""
    store = _mock_claim_store()
    mgr = _mock_memory_manager(
        get_next_level_return="long_term",
        evaluate_promotion_basis_return=_default_promotion_basis(),
        evaluate_demotion_basis_return=MagicMock(),  # non-None = demote eligible
    )
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="working", created_at="2026-01-01T00:00:00Z")
    result = service._maybe_auto_promote(row)
    assert result is None


def test_auto_promote_returns_dict_on_success() -> None:
    """Successful auto-promotion returns from/to level dict."""
    store = _mock_claim_store(
        set_memory_level_return=FakeMemoryLevelChangeResult(
            found=True,
            changed=True,
            previous_level="working",
            current_level="long_term",
        ),
    )
    mgr = _mock_memory_manager(
        get_next_level_return="long_term",
        evaluate_promotion_basis_return=_default_promotion_basis(),
        evaluate_demotion_basis_return=None,
    )
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="working", created_at="2026-01-01T00:00:00Z")
    result = service._maybe_auto_promote(row)
    assert result is not None
    assert result["from_level"] == "working"
    assert result["to_level"] == "long_term"
    assert result["reason"] == "auto_promote_recall"


def test_auto_promote_returns_none_when_not_changed() -> None:
    """When set_memory_level says not changed, returns None."""
    store = _mock_claim_store(
        set_memory_level_return=FakeMemoryLevelChangeResult(
            found=True,
            changed=False,
            previous_level="working",
            current_level="working",
        ),
    )
    mgr = _mock_memory_manager(
        get_next_level_return="long_term",
        evaluate_promotion_basis_return=_default_promotion_basis(),
        evaluate_demotion_basis_return=None,
    )
    service = _make_service(claim_store=store, memory_manager=mgr)

    row = FakeClaimRow(id="c1", memory_level="working", created_at="2026-01-01T00:00:00Z")
    result = service._maybe_auto_promote(row)
    assert result is None


# ---------------------------------------------------------------------------
# load_session_memories
# ---------------------------------------------------------------------------


def test_load_session_memories_returns_empty_when_not_included() -> None:
    """Empty selection when include_session=False."""
    service = _make_service()
    result = service.load_session_memories(
        include_session=False,
        session_id="s1",
        user_id=None,
        limit=10,
        now_iso=None,
    )
    assert result.visible_memories == []
    assert result.total_count == 0


def test_load_session_memories_returns_empty_when_no_session_id() -> None:
    """Empty selection when session_id is None."""
    service = _make_service()
    result = service.load_session_memories(
        include_session=True,
        session_id=None,
        user_id=None,
        limit=10,
        now_iso=None,
    )
    assert result.visible_memories == []


def test_load_session_memories_returns_empty_when_no_store() -> None:
    """Empty selection when session_memory_store is None."""
    service = _make_service(session_memory_store=None)
    result = service.load_session_memories(
        include_session=True,
        session_id="s1",
        user_id=None,
        limit=10,
        now_iso=None,
    )
    assert result.visible_memories == []


def test_load_session_memories_returns_empty_when_limit_zero() -> None:
    """Empty selection when limit < 1."""
    store = MagicMock()
    service = _make_service(session_memory_store=store)
    result = service.load_session_memories(
        include_session=True,
        session_id="s1",
        user_id=None,
        limit=0,
        now_iso=None,
    )
    assert result.visible_memories == []


def test_load_session_memories_returns_filtered_and_limited() -> None:
    """Session memories are filtered by user_id, sorted, and limited."""
    row1 = FakeSessionMemoryRow(
        id="m1", session_id="s1", user_id="u1", content="a", created_at="2026-05-01T10:00:00Z"
    )
    row2 = FakeSessionMemoryRow(
        id="m2", session_id="s1", user_id="u2", content="b", created_at="2026-05-02T10:00:00Z"
    )
    row3 = FakeSessionMemoryRow(
        id="m3", session_id="s1", user_id="u1", content="c", created_at="2026-05-03T10:00:00Z"
    )

    store = MagicMock()
    store.list_by_session.return_value = [row1, row2, row3]
    service = _make_service(session_memory_store=store)

    result = service.load_session_memories(
        include_session=True,
        session_id="s1",
        user_id="u1",
        limit=1,
        now_iso=None,
    )
    # Two rows for u1, limited to 1
    assert result.total_count == 2
    assert len(result.visible_memories) == 1
    assert result.visible_memories[0]["id"] == "m3"  # most recent first


# ---------------------------------------------------------------------------
# build_memory_audit
# ---------------------------------------------------------------------------


def test_build_memory_audit_returns_none_when_not_requested() -> None:
    """Returns None when include_memory_audit=False."""
    service = _make_service()
    result = service.build_memory_audit(
        claims=[],
        claim_rows_by_id={},
        include_memory_audit=False,
        now_iso=None,
    )
    assert result is None


def test_build_memory_audit_returns_counts() -> None:
    """Audit includes level counts and eligibility."""
    inspect_result = FakeMemoryInspectResult(
        eligible_actions=["promote"],
    )
    mgr = _mock_memory_manager(inspect_claim_return=inspect_result)
    service = _make_service(memory_manager=mgr)

    claims = [{"id": "c1", "memory_level": "working"}]
    row = FakeClaimRow(id="c1", memory_level="working")
    result = service.build_memory_audit(
        claims=claims,
        claim_rows_by_id={"c1": row},
        include_memory_audit=True,
        now_iso=None,
    )
    assert result is not None
    assert result["visible_claim_count"] == 1
    assert result["level_counts"]["working"] == 1
    assert result["promote_eligible_count"] == 1
    assert result["demote_eligible_count"] == 0


def test_build_memory_audit_detects_mixed_eligibility() -> None:
    """Claims with both promote and demote eligibility are counted."""
    inspect_result = FakeMemoryInspectResult(
        eligible_actions=["promote", "demote"],
    )
    mgr = _mock_memory_manager(inspect_claim_return=inspect_result)
    service = _make_service(memory_manager=mgr)

    claims = [{"id": "c1", "memory_level": "working"}]
    row = FakeClaimRow(id="c1", memory_level="working")
    result = service.build_memory_audit(
        claims=claims,
        claim_rows_by_id={"c1": row},
        include_memory_audit=True,
        now_iso=None,
    )
    assert result is not None
    assert result["mixed_eligibility_count"] == 1


def test_build_memory_audit_counts_auto_promoted() -> None:
    """Claims with auto_promotion key are counted."""
    inspect_result = FakeMemoryInspectResult(eligible_actions=[])
    mgr = _mock_memory_manager(inspect_claim_return=inspect_result)
    service = _make_service(memory_manager=mgr)

    claims = [{"id": "c1", "memory_level": "working", "auto_promotion": {"from": "working"}}]
    row = FakeClaimRow(id="c1", memory_level="working")
    result = service.build_memory_audit(
        claims=claims,
        claim_rows_by_id={"c1": row},
        include_memory_audit=True,
        now_iso=None,
    )
    assert result is not None
    assert result["auto_promoted_claim_count"] == 1
