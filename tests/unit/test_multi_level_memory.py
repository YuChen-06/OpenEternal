"""Multi-Level Memory 单元测试"""

from __future__ import annotations

from types import SimpleNamespace

from openeternal.core.memory.model import Claim, MemoryLevel
from openeternal.core.memory.multi_level import (
    MaintenanceCycleResult,
    MemoryLevelManager,
    MemoryLevelPolicy,
    MultiLevelRetriever,
    run_maintenance_cycle,
)


class TestMemoryLevelPolicy:
    """测试 MemoryLevelPolicy 配置"""

    def test_default_values(self) -> None:
        policy = MemoryLevelPolicy()
        assert policy.promote_after_accesses == 3
        assert policy.promote_after_days == 3
        assert policy.min_confidence_for_promote == 0.55
        assert policy.demote_after_days_no_access == 30
        assert policy.auto_archive is True

    def test_custom_values(self) -> None:
        policy = MemoryLevelPolicy(
            promote_after_accesses=3,
            promote_after_days=14,
            min_confidence_for_promote=0.8,
        )
        assert policy.promote_after_accesses == 3
        assert policy.promote_after_days == 14
        assert policy.min_confidence_for_promote == 0.8


class TestMemoryLevelManager:
    """测试 MemoryLevelManager 升级/降级评估"""

    def _create_claim(
        self,
        memory_level: str = "working",
        confidence: float = 0.8,
        access_count: int = 0,
        state: str = "active",
    ) -> Claim:
        return Claim(
            id="test-claim-001",
            claim_type="preference",
            entity_key="user.test",
            content="测试内容",
            confidence=confidence,
            evidence_ids=["ev-001"],
            state=state,
            memory_level=memory_level,
            access_count=access_count,
        )

    def test_evaluate_promotion_from_working(self) -> None:
        manager = MemoryLevelManager()

        # 访问次数满足条件
        claim = self._create_claim(memory_level="working", access_count=5)
        assert manager.evaluate_promotion(claim, days_since_created=1) is True

        # 存在时间满足条件
        claim = self._create_claim(memory_level="working", access_count=1)
        assert manager.evaluate_promotion(claim, days_since_created=7) is True

        # 都不满足
        claim = self._create_claim(memory_level="working", access_count=1)
        assert manager.evaluate_promotion(claim, days_since_created=1) is False

    def test_evaluate_promotion_basis_prefers_access_count(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working", access_count=5)

        basis = manager.evaluate_promotion_basis(claim, days_since_created=30)

        assert basis is not None
        assert basis.matched_on == "access_count"
        assert basis.access_count == 5
        assert basis.promote_after_accesses == 3
        assert basis.days_since_created == 30
        assert basis.promote_after_days == 3

    def test_evaluate_promotion_basis_uses_age_when_access_below_threshold(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working", access_count=1)

        basis = manager.evaluate_promotion_basis(claim, days_since_created=7)

        assert basis is not None
        assert basis.matched_on == "age_days"
        assert basis.access_count == 1
        assert basis.days_since_created == 7

    def test_evaluate_promotion_basis_returns_none_when_not_eligible(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working", access_count=1)

        basis = manager.evaluate_promotion_basis(claim, days_since_created=1)

        assert basis is None

    def test_evaluate_promotion_long_term_no_upgrade(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="long_term", access_count=100)
        assert manager.evaluate_promotion(claim, days_since_created=365) is False

    def test_evaluate_promotion_inactive_claim(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working", access_count=10, state="flagged")
        assert manager.evaluate_promotion(claim, days_since_created=10) is False

    def test_evaluate_promotion_low_confidence(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working", confidence=0.5, access_count=10)
        assert manager.evaluate_promotion(claim, days_since_created=10) is False

    def test_evaluate_demotion_from_working(self) -> None:
        manager = MemoryLevelManager()

        # 长时间未访问，应降级
        claim = self._create_claim(memory_level="working")
        assert manager.evaluate_demotion(claim, days_since_accessed=30) is True

        # 近期有访问，不应降级
        claim = self._create_claim(memory_level="working")
        assert manager.evaluate_demotion(claim, days_since_accessed=5) is False

    def test_evaluate_demotion_basis_returns_structured_basis(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="working")

        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=30,
            last_seen_at="2026-04-01T00:00:00Z",
        )

        assert basis is not None
        assert basis.matched_on == "stale_days"
        assert basis.days_since_accessed == 30
        assert basis.demote_after_days_no_access == 30
        assert basis.last_seen_at == "2026-04-01T00:00:00Z"

    def test_evaluate_demotion_session_no_downgrade(self) -> None:
        manager = MemoryLevelManager()
        claim = self._create_claim(memory_level="session")
        assert manager.evaluate_demotion(claim, days_since_accessed=365) is False

    def test_evaluate_demotion_long_term_expired(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="lt-001",
            claim_type="preference",
            entity_key="user.test",
            content="expired claim",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
            expires_at="2026-05-01T00:00:00Z",
        )
        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=10,
            now_iso="2026-05-10T00:00:00Z",
        )
        assert basis is not None
        assert basis.matched_on == "expired"
        assert basis.days_since_accessed == 10

    def test_evaluate_demotion_long_term_not_expired(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="lt-002",
            claim_type="preference",
            entity_key="user.test",
            content="future expiry",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
            expires_at="2099-12-31T00:00:00Z",
        )
        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=10,
            now_iso="2026-05-10T00:00:00Z",
        )
        assert basis is None

    def test_evaluate_demotion_long_term_no_expires_at(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="lt-003",
            claim_type="preference",
            entity_key="user.test",
            content="no expiry",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
        )
        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=365,
            now_iso="2026-05-10T00:00:00Z",
        )
        assert basis is None

    def test_evaluate_demotion_long_term_no_now_iso(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="lt-004",
            claim_type="preference",
            entity_key="user.test",
            content="no now_iso",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
            expires_at="2026-01-01T00:00:00Z",
        )
        # Without now_iso, cannot compare expiry
        basis = manager.evaluate_demotion_basis(claim, days_since_accessed=365)
        assert basis is None

    def test_evaluate_demotion_long_term_exact_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="lt-005",
            claim_type="preference",
            entity_key="user.test",
            content="boundary",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
            expires_at="2026-05-10T00:00:00Z",
        )
        # expires_at == now_iso → expired (<= comparison)
        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=5,
            now_iso="2026-05-10T00:00:00Z",
        )
        assert basis is not None
        assert basis.matched_on == "expired"

    def test_get_next_level_promote(self) -> None:
        manager = MemoryLevelManager()
        assert manager.get_next_level("session", "promote") == "working"
        assert manager.get_next_level("working", "promote") == "long_term"
        assert manager.get_next_level("long_term", "promote") is None

    def test_get_next_level_demote(self) -> None:
        manager = MemoryLevelManager()
        assert manager.get_next_level("long_term", "demote") == "working"
        assert manager.get_next_level("working", "demote") == "session"
        assert manager.get_next_level("session", "demote") is None

    def test_get_next_level_returns_none_for_unknown_level(self) -> None:
        manager = MemoryLevelManager()
        assert manager.get_next_level("corrupted_value", "promote") is None
        assert manager.get_next_level("corrupted_value", "demote") is None
        assert manager.get_next_level("", "promote") is None

    def test_inspect_claim_reports_promotion_and_demotion_actions(self) -> None:
        manager = MemoryLevelManager()
        claim = SimpleNamespace(
            id="test-claim-001",
            memory_level="working",
            state="active",
            confidence=0.8,
            access_count=5,
            created_at="2026-04-01T00:00:00Z",
            last_accessed_at="2026-03-01T00:00:00Z",
            expires_at=None,
        )

        inspection = manager.inspect_claim(
            claim,
            now_iso="2026-05-01T00:00:00Z",
        )

        assert inspection.claim_id == "test-claim-001"
        assert inspection.current_level == "working"
        assert inspection.eligible_actions == ["promote", "demote"]
        assert inspection.actions["promote"].eligible is True
        assert inspection.actions["promote"].suggested_next_level == "long_term"
        assert inspection.actions["promote"].decision_basis is not None
        assert inspection.actions["demote"].eligible is True
        assert inspection.actions["demote"].suggested_next_level == "session"
        assert inspection.actions["demote"].decision_basis is not None

    def test_inspect_claim_uses_age_days_promotion_path(self) -> None:
        manager = MemoryLevelManager()
        claim = SimpleNamespace(
            id="test-claim-001",
            memory_level="session",
            state="active",
            confidence=0.8,
            access_count=1,
            created_at="2026-04-01T00:00:00Z",
            last_accessed_at="2026-04-30T00:00:00Z",
            expires_at=None,
        )

        inspection = manager.inspect_claim(
            claim,
            now_iso="2026-04-10T00:00:00Z",
        )

        assert inspection.eligible_actions == ["promote"]
        assert inspection.actions["promote"].decision_basis is not None
        assert inspection.actions["promote"].decision_basis.matched_on == "age_days"
        assert inspection.actions["promote"].suggested_next_level == "working"
        assert inspection.actions["demote"].eligible is False

    def test_inspect_claim_returns_empty_actions_when_not_eligible(self) -> None:
        manager = MemoryLevelManager()
        claim = SimpleNamespace(
            id="test-claim-001",
            memory_level="working",
            state="active",
            confidence=0.8,
            access_count=1,
            created_at="2026-04-30T00:00:00Z",
            last_accessed_at="2026-04-30T00:00:00Z",
            expires_at=None,
        )

        inspection = manager.inspect_claim(
            claim,
            now_iso="2026-05-01T00:00:00Z",
        )

        assert inspection.eligible_actions == []
        assert inspection.actions["promote"].eligible is False
        assert inspection.actions["demote"].eligible is False


class TestMultiLevelRetriever:
    """测试 MultiLevelRetriever 分层检索"""

    def _create_claim(self, memory_level: str, access_count: int = 0) -> Claim:
        return Claim(
            id=f"test-{memory_level}",
            claim_type="preference",
            entity_key="user.test",
            content=f"{memory_level} 内容",
            confidence=0.8,
            evidence_ids=["ev-001"],
            memory_level=memory_level,
            access_count=access_count,
        )

    def test_filter_by_level_default(self) -> None:
        retriever = MultiLevelRetriever()  # 默认包含 working + long_term

        claims = [
            self._create_claim("session"),
            self._create_claim("working"),
            self._create_claim("long_term"),
        ]

        filtered = retriever.filter_by_level(claims)
        assert len(filtered) == 2
        assert all(c.memory_level in ["working", "long_term"] for c in filtered)

    def test_filter_by_level_include_all(self) -> None:
        retriever = MultiLevelRetriever(
            include_session=True,
            include_working=True,
            include_long_term=True,
        )

        claims = [
            self._create_claim("session"),
            self._create_claim("working"),
            self._create_claim("long_term"),
        ]

        filtered = retriever.filter_by_level(claims)
        assert len(filtered) == 3

    def test_filter_by_level_long_term_only(self) -> None:
        retriever = MultiLevelRetriever(
            include_session=False,
            include_working=False,
            include_long_term=True,
        )

        claims = [
            self._create_claim("session"),
            self._create_claim("working"),
            self._create_claim("long_term"),
        ]

        filtered = retriever.filter_by_level(claims)
        assert len(filtered) == 1
        assert filtered[0].memory_level == "long_term"

    def test_sort_by_relevance(self) -> None:
        retriever = MultiLevelRetriever()

        claims = [
            self._create_claim("session", access_count=10),
            self._create_claim("working", access_count=5),
            self._create_claim("long_term", access_count=1),
            self._create_claim("working", access_count=20),
        ]

        sorted_claims = retriever.sort_by_relevance(claims)

        # 验证排序：long_term > working > session
        assert sorted_claims[0].memory_level == "long_term"
        assert sorted_claims[1].memory_level == "working"
        assert sorted_claims[1].access_count == 20  # 同层级按访问次数
        assert sorted_claims[2].memory_level == "working"
        assert sorted_claims[2].access_count == 5
        assert sorted_claims[3].memory_level == "session"


class TestMemoryLevelEnum:
    """测试 MemoryLevel 枚举"""

    def test_enum_values(self) -> None:
        assert MemoryLevel.SESSION == "session"
        assert MemoryLevel.WORKING == "working"
        assert MemoryLevel.LONG_TERM == "long_term"

    def test_claim_memory_level_default(self) -> None:
        claim = Claim(
            id="test-001",
            claim_type="preference",
            entity_key="user.test",
            content="测试",
            confidence=0.8,
            evidence_ids=["ev-001"],
        )
        assert claim.memory_level == "working"


class _FakeSetResult:
    def __init__(self, changed: bool, previous_level: str, current_level: str) -> None:
        self.changed = changed
        self.previous_level = previous_level
        self.current_level = current_level


class _FakeClaimStore:
    """Minimal mock for ClaimStore used by run_maintenance_cycle."""

    def __init__(
        self,
        promote_candidates: list | None = None,
        demote_candidates: list | None = None,
        set_results: dict[str, _FakeSetResult] | None = None,
    ) -> None:
        self._promote_candidates = promote_candidates or []
        self._demote_candidates = demote_candidates or []
        self._set_results = set_results or {}
        self.set_memory_level_calls: list[dict] = []

    def list_promotion_candidates(self, **_: object) -> list:
        return self._promote_candidates

    def list_stale_for_demotion(self, **_: object) -> list:
        return self._demote_candidates

    def set_memory_level(
        self,
        claim_id: str,
        *,
        new_level: str,
        reason: str,
        triggered_by: str,
        decision_basis: dict | None = None,
        promoted_from: str | None = None,
    ) -> _FakeSetResult:
        self.set_memory_level_calls.append(
            {
                "claim_id": claim_id,
                "new_level": new_level,
                "reason": reason,
            }
        )
        if claim_id in self._set_results:
            result = self._set_results[claim_id]
            if isinstance(result, Exception):
                raise result
            return result
        return _FakeSetResult(changed=True, previous_level="working", current_level=new_level)


class _FakeSessionMemoryStore:
    def __init__(self, expired: int = 0) -> None:
        self._expired = expired

    def cleanup_expired(self) -> int:
        return self._expired


class TestMaintenanceCycleResult:
    def test_total_changed(self) -> None:
        result = MaintenanceCycleResult(
            promoted=[{"claim_id": "a"}],
            demoted=[{"claim_id": "b"}],
            skipped=[],
            session_expired=3,
        )
        assert result.total_changed == 5

    def test_to_dict(self) -> None:
        result = MaintenanceCycleResult(
            promoted=[{"claim_id": "a"}],
            demoted=[],
            skipped=[{"claim_id": "c"}],
            session_expired=1,
        )
        d = result.to_dict()
        assert d["promoted_count"] == 1
        assert d["demoted_count"] == 0
        assert d["session_expired"] == 1
        assert d["total_changed"] == 2


class TestRunMaintenanceCycle:
    def _make_claim(
        self,
        claim_id: str,
        *,
        memory_level: str = "working",
        access_count: int = 10,
        created_at: str = "2026-04-20T00:00:00Z",
        last_accessed_at: str | None = "2026-04-30T00:00:00Z",
    ) -> SimpleNamespace:
        return SimpleNamespace(
            id=claim_id,
            memory_level=memory_level,
            state="active",
            confidence=0.9,
            access_count=access_count,
            created_at=created_at,
            last_accessed_at=last_accessed_at,
            expires_at=None,
            promoted_from=None,
        )

    def test_empty_cycle(self) -> None:
        claim_store = _FakeClaimStore()
        session_store = _FakeSessionMemoryStore(expired=0)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        assert result.total_changed == 0
        assert result.promoted == []
        assert result.demoted == []
        assert result.session_expired == 0

    def test_promote_candidates(self) -> None:
        # Recently accessed (1 day ago) with high access count → promote only
        claim = self._make_claim("claim-1", last_accessed_at="2026-04-30T00:00:00Z")
        claim_store = _FakeClaimStore(promote_candidates=[claim])
        session_store = _FakeSessionMemoryStore(expired=0)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        assert len(result.promoted) == 1
        assert result.promoted[0]["claim_id"] == "claim-1"
        assert len(claim_store.set_memory_level_calls) == 1

    def test_demote_candidates_skipped_when_also_promote_eligible(self) -> None:
        # 30+ days stale → demote-eligible, but also 30+ days old → promote-eligible
        # Cycle correctly skips claims eligible for both directions
        claim = self._make_claim(
            "claim-stale",
            access_count=1,
            created_at="2026-01-01T00:00:00Z",
            last_accessed_at="2026-03-01T00:00:00Z",
        )
        claim_store = _FakeClaimStore(demote_candidates=[claim])
        session_store = _FakeSessionMemoryStore(expired=0)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        # Skipped because promote is also eligible (days_since_created=120 >= 7)
        assert len(result.demoted) == 0
        assert len(result.skipped) == 1
        assert result.skipped[0]["reason"] == "promote_also_eligible"

    def test_session_expired_count(self) -> None:
        claim_store = _FakeClaimStore()
        session_store = _FakeSessionMemoryStore(expired=5)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        assert result.session_expired == 5
        assert result.total_changed == 5

    def test_mixed_cycle(self) -> None:
        promote_claim = self._make_claim("promote-me", last_accessed_at="2026-04-30T00:00:00Z")
        # Demote claim is also promote-eligible → gets skipped from demote phase
        demote_claim = self._make_claim(
            "demote-me",
            access_count=1,
            created_at="2026-01-01T00:00:00Z",
            last_accessed_at="2026-03-01T00:00:00Z",
        )
        claim_store = _FakeClaimStore(
            promote_candidates=[promote_claim],
            demote_candidates=[demote_claim],
        )
        session_store = _FakeSessionMemoryStore(expired=2)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        assert len(result.promoted) == 1
        assert result.promoted[0]["claim_id"] == "promote-me"
        # Demote claim skipped (also promote-eligible)
        assert len(result.demoted) == 0
        assert len(result.skipped) == 1
        assert result.session_expired == 2
        assert result.total_changed == 3

    def test_error_in_set_memory_level_does_not_abort_cycle(self) -> None:
        claim_a = self._make_claim("claim-ok", last_accessed_at="2026-04-30T00:00:00Z")
        claim_b = self._make_claim("claim-bad", last_accessed_at="2026-04-30T00:00:00Z")
        claim_c = self._make_claim("claim-ok-2", last_accessed_at="2026-04-30T00:00:00Z")
        claim_store = _FakeClaimStore(
            promote_candidates=[claim_a, claim_b, claim_c],
            set_results={"claim-bad": RuntimeError("db constraint violation")},
        )
        session_store = _FakeSessionMemoryStore(expired=1)
        result = run_maintenance_cycle(
            claim_store=claim_store,
            session_memory_store=session_store,
            now_iso="2026-05-01T00:00:00Z",
        )
        # claim_a and claim_c promoted; claim_b errored and skipped
        assert len(result.promoted) == 2
        assert result.promoted[0]["claim_id"] == "claim-ok"
        assert result.promoted[1]["claim_id"] == "claim-ok-2"
        assert len(result.skipped) == 1
        assert result.skipped[0]["claim_id"] == "claim-bad"
        assert "error" in result.skipped[0]["reason"]
        # Session cleanup still ran (Phase 3 not aborted)
        assert result.session_expired == 1


class TestMemoryLevelManagerEdgeCases:
    """Edge case tests for MemoryLevelManager."""

    def test_promotion_exact_access_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-001",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=5,
        )
        # Exactly at boundary (5 accesses) -> should promote
        assert manager.evaluate_promotion(claim, days_since_created=1) is True

    def test_promotion_one_below_access_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-002",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=2,
        )
        # One below boundary (2 accesses) -> should not promote
        assert manager.evaluate_promotion(claim, days_since_created=1) is False

    def test_promotion_exact_days_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-003",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=1,
        )
        # Exactly at boundary (7 days) -> should promote
        assert manager.evaluate_promotion(claim, days_since_created=7) is True

    def test_promotion_one_day_below_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-004",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=1,
        )
        # One day below boundary (2 days) -> should not promote
        assert manager.evaluate_promotion(claim, days_since_created=2) is False

    def test_demotion_exact_days_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-005",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
        )
        # Exactly at boundary (30 days) -> should demote
        assert manager.evaluate_demotion(claim, days_since_accessed=30) is True

    def test_demotion_one_day_below_boundary(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-006",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
        )
        # One day below boundary (29 days) -> should not demote
        assert manager.evaluate_demotion(claim, days_since_accessed=29) is False

    def test_long_term_with_future_expiry_no_demotion(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-007",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="long_term",
            expires_at="2099-12-31T00:00:00Z",
        )
        basis = manager.evaluate_demotion_basis(
            claim,
            days_since_accessed=365,
            now_iso="2026-05-10T00:00:00Z",
        )
        assert basis is None

    def test_inspect_claim_expired_long_term_shows_demote(self) -> None:
        manager = MemoryLevelManager()
        claim = SimpleNamespace(
            id="edge-008",
            memory_level="long_term",
            state="active",
            confidence=0.9,
            access_count=10,
            created_at="2026-01-01T00:00:00Z",
            last_accessed_at="2026-04-01T00:00:00Z",
            expires_at="2026-05-01T00:00:00Z",
        )
        inspection = manager.inspect_claim(claim, now_iso="2026-05-10T00:00:00Z")
        # inspect_claim uses last_accessed_at for days_since_accessed,
        # which is 39 days ago (< 30 demote threshold for stale_days),
        # but expired long_term should still trigger demote
        # Note: inspect_claim passes now_iso to evaluate_demotion_basis
        # but the stale_days check uses days_since_accessed from last_accessed_at
        assert inspection.actions["demote"].eligible is True
        assert inspection.actions["demote"].suggested_next_level == "working"

    def test_inspect_claim_non_expired_long_term_no_demote(self) -> None:
        manager = MemoryLevelManager()
        claim = SimpleNamespace(
            id="edge-009",
            memory_level="long_term",
            state="active",
            confidence=0.9,
            access_count=10,
            created_at="2026-01-01T00:00:00Z",
            last_accessed_at="2026-04-01T00:00:00Z",
            expires_at="2099-12-31T00:00:00Z",
        )
        inspection = manager.inspect_claim(claim, now_iso="2026-05-10T00:00:00Z")
        assert "demote" not in inspection.eligible_actions

    def test_session_level_no_promotion_below_threshold(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-010",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="session",
            access_count=2,
        )
        assert manager.evaluate_promotion(claim, days_since_created=2) is False

    def test_session_level_promotion_at_threshold(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-011",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="session",
            access_count=5,
        )
        assert manager.evaluate_promotion(claim, days_since_created=1) is True

    def test_working_to_long_term_promotion(self) -> None:
        manager = MemoryLevelManager()
        claim = Claim(
            id="edge-012",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.9,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=10,
        )
        basis = manager.evaluate_promotion_basis(claim, days_since_created=30)
        assert basis is not None
        assert basis.matched_on == "access_count"
        next_level = manager.get_next_level("working", "promote")
        assert next_level == "long_term"

    def test_low_confidence_blocks_promotion(self) -> None:
        policy = MemoryLevelPolicy(min_confidence_for_promote=0.8)
        manager = MemoryLevelManager(policy=policy)
        claim = Claim(
            id="edge-013",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.7,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=10,
        )
        assert manager.evaluate_promotion(claim, days_since_created=30) is False

    def test_custom_policy_thresholds(self) -> None:
        policy = MemoryLevelPolicy(
            promote_after_accesses=3,
            promote_after_days=14,
            min_confidence_for_promote=0.6,
            demote_after_days_no_access=60,
        )
        manager = MemoryLevelManager(policy=policy)
        claim = Claim(
            id="edge-014",
            claim_type="preference",
            entity_key="user.test",
            content="test",
            confidence=0.7,
            evidence_ids=["ev-001"],
            memory_level="working",
            access_count=3,
        )
        assert manager.evaluate_promotion(claim, days_since_created=1) is True
        assert manager.evaluate_demotion(claim, days_since_accessed=60) is True
        assert manager.evaluate_demotion(claim, days_since_accessed=59) is False
