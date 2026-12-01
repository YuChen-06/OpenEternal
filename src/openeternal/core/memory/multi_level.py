"""Multi-Level Memory 核心实现

分层记忆架构：Session / Working / Long-term
参考：plan-multi-level-memory.md
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

from openeternal.utils.time import parse_iso_utc as _parse_iso_utc

if TYPE_CHECKING:
    from openeternal.infrastructure.db.claim_store import ClaimStore
    from openeternal.infrastructure.db.memory_store import SessionMemoryStore


def _get_feedback_signal(claim: ClaimLike) -> str | None:
    """Extract feedback signal from claim metadata_json, if any."""
    raw = getattr(claim, "metadata_json", None)
    if not raw:
        return None
    try:
        if isinstance(raw, str):
            metadata = json.loads(raw)
        elif isinstance(raw, dict):
            metadata = raw
        else:
            return None
        if isinstance(metadata, dict):
            fb = metadata.get("feedback")
            if isinstance(fb, dict):
                return fb.get("signal")
    except (json.JSONDecodeError, TypeError):
        pass  # fall through to return None
    return None


class ClaimLike(Protocol):
    id: str
    memory_level: str
    state: str
    confidence: float
    access_count: int
    created_at: str
    last_accessed_at: str | None
    expires_at: str | None
    metadata_json: str | None


TClaim = TypeVar("TClaim", bound=ClaimLike)


@dataclass
class MemoryLevelPolicy:
    """记忆层级策略配置

    定义自动升级/降级的阈值条件。
    """

    # 升级条件
    promote_after_accesses: int = 3  # 访问 N 次后升级
    promote_after_days: int = 3  # 存在 N 天后升级
    min_confidence_for_promote: float = 0.55  # 最低置信度要求

    # 降级条件
    demote_after_days_no_access: int = 30  # N 天未访问降级
    auto_archive: bool = True  # 过期后归档而非删除


@dataclass(frozen=True)
class PromotionDecisionBasis:
    """Structured basis for a promotion decision."""

    matched_on: str
    access_count: int
    promote_after_accesses: int
    days_since_created: int
    promote_after_days: int
    confidence: float
    min_confidence_for_promote: float


@dataclass(frozen=True)
class DemotionDecisionBasis:
    """Structured basis for a demotion decision."""

    matched_on: str
    days_since_accessed: int
    demote_after_days_no_access: int
    last_seen_at: str | None


@dataclass(frozen=True)
class MemoryActionInspection:
    eligible: bool
    suggested_next_level: str | None
    decision_basis: PromotionDecisionBasis | DemotionDecisionBasis | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "eligible": self.eligible,
            "suggested_next_level": self.suggested_next_level,
            "decision_basis": None,
        }
        if self.decision_basis is not None:
            payload["decision_basis"] = asdict(self.decision_basis)
        return payload


@dataclass(frozen=True)
class MemoryInspectResult:
    claim_id: str
    current_level: str
    state: str
    eligible_actions: list[str]
    actions: dict[str, MemoryActionInspection]

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "current_level": self.current_level,
            "state": self.state,
            "eligible_actions": list(self.eligible_actions),
            "actions": {
                action: inspection.to_dict() for action, inspection in self.actions.items()
            },
        }


class MemoryLevelManager:
    """记忆层级管理器

    负责评估和执行 Claim 的升级/降级。
    """

    def __init__(self, policy: MemoryLevelPolicy | None = None) -> None:
        self.policy = policy or MemoryLevelPolicy()

    def evaluate_promotion(self, claim: ClaimLike, days_since_created: int) -> bool:
        """评估 Claim 是否满足升级条件

        Args:
            claim: 待评估的 Claim
            days_since_created: 创建至今的天数

        Returns:
            True 表示满足升级条件
        """
        return self.evaluate_promotion_basis(claim, days_since_created) is not None

    def evaluate_promotion_basis(
        self,
        claim: ClaimLike,
        days_since_created: int,
    ) -> PromotionDecisionBasis | None:
        # 已经是 long_term 不再升级
        if claim.memory_level == "long_term":
            return None

        # 状态检查
        if claim.state != "active":
            return None

        # 置信度检查
        if claim.confidence < self.policy.min_confidence_for_promote:
            return None

        # Feedback 权重
        feedback_signal = _get_feedback_signal(claim)
        if feedback_signal == "wrong":
            return None  # 用户标记为错误，跳过 promotion

        effective_threshold = (
            1 if feedback_signal == "useful" else self.policy.promote_after_accesses
        )

        # 访问次数检查
        if claim.access_count >= effective_threshold:
            return PromotionDecisionBasis(
                matched_on="access_count",
                access_count=int(claim.access_count or 0),
                promote_after_accesses=self.policy.promote_after_accesses,
                days_since_created=days_since_created,
                promote_after_days=self.policy.promote_after_days,
                confidence=float(claim.confidence or 0.0),
                min_confidence_for_promote=self.policy.min_confidence_for_promote,
            )

        # 存在时间检查
        if days_since_created >= self.policy.promote_after_days:
            return PromotionDecisionBasis(
                matched_on="age_days",
                access_count=int(claim.access_count or 0),
                promote_after_accesses=self.policy.promote_after_accesses,
                days_since_created=days_since_created,
                promote_after_days=self.policy.promote_after_days,
                confidence=float(claim.confidence or 0.0),
                min_confidence_for_promote=self.policy.min_confidence_for_promote,
            )

        return None

    def evaluate_demotion(self, claim: ClaimLike, days_since_accessed: int) -> bool:
        """评估 Claim 是否满足降级条件

        Args:
            claim: 待评估的 Claim
            days_since_accessed: 最后访问至今的天数

        Returns:
            True 表示满足降级条件
        """
        return self.evaluate_demotion_basis(claim, days_since_accessed) is not None

    def evaluate_demotion_basis(
        self,
        claim: ClaimLike,
        days_since_accessed: int,
        *,
        last_seen_at: str | None = None,
        now_iso: str | None = None,
    ) -> DemotionDecisionBasis | None:
        # session 级不再降级
        if claim.memory_level == "session":
            return None

        # long_term 很少自动降级（除非明确过期）
        if claim.memory_level == "long_term":
            if claim.expires_at and now_iso and claim.expires_at <= now_iso:
                return DemotionDecisionBasis(
                    matched_on="expired",
                    days_since_accessed=days_since_accessed,
                    demote_after_days_no_access=self.policy.demote_after_days_no_access,
                    last_seen_at=last_seen_at,
                )
            return None

        # working 级：长时间未访问降级到 session
        if (
            claim.memory_level == "working"
            and days_since_accessed >= self.policy.demote_after_days_no_access
        ):
            return DemotionDecisionBasis(
                matched_on="stale_days",
                days_since_accessed=days_since_accessed,
                demote_after_days_no_access=self.policy.demote_after_days_no_access,
                last_seen_at=last_seen_at,
            )
        return None

    def get_next_level(self, current_level: str, direction: str) -> str | None:
        """获取下一个层级

        Args:
            current_level: 当前层级 (session/working/long_term)
            direction: "promote" 或 "demote"

        Returns:
            下一层级，或 None 如果已到边界
        """
        levels = ["session", "working", "long_term"]
        if current_level not in levels:
            return None
        idx = levels.index(current_level)

        if direction == "promote":
            return levels[idx + 1] if idx < len(levels) - 1 else None
        elif direction == "demote":
            return levels[idx - 1] if idx > 0 else None
        return None

    def inspect_claim(
        self,
        claim: ClaimLike,
        *,
        now_iso: str | None = None,
    ) -> MemoryInspectResult:
        now_dt = _parse_iso_utc(now_iso) or datetime.now(timezone.utc)

        created_at = _parse_iso_utc(getattr(claim, "created_at", None))
        days_since_created: int | None = None
        if created_at is not None:
            days_since_created = max((now_dt - created_at).days, 0)

        last_seen_text = getattr(claim, "last_accessed_at", None) or getattr(
            claim,
            "created_at",
            None,
        )
        last_seen_at = _parse_iso_utc(last_seen_text)
        days_since_accessed: int | None = None
        if last_seen_at is not None:
            days_since_accessed = max((now_dt - last_seen_at).days, 0)

        promote_basis = None
        if days_since_created is not None:
            promote_basis = self.evaluate_promotion_basis(claim, days_since_created)
        promote_action = MemoryActionInspection(
            eligible=promote_basis is not None,
            suggested_next_level=(
                self.get_next_level(claim.memory_level, "promote")
                if promote_basis is not None
                else None
            ),
            decision_basis=promote_basis,
        )

        demotion_basis = None
        if days_since_accessed is not None:
            demotion_basis = self.evaluate_demotion_basis(
                claim,
                days_since_accessed,
                last_seen_at=last_seen_text,
                now_iso=now_iso,
            )
        demote_action = MemoryActionInspection(
            eligible=demotion_basis is not None,
            suggested_next_level=(
                self.get_next_level(claim.memory_level, "demote")
                if demotion_basis is not None
                else None
            ),
            decision_basis=demotion_basis,
        )

        actions = {
            "promote": promote_action,
            "demote": demote_action,
        }
        eligible_actions = [action for action, inspection in actions.items() if inspection.eligible]
        return MemoryInspectResult(
            claim_id=str(getattr(claim, "id", "")),
            current_level=str(getattr(claim, "memory_level", "")),
            state=str(getattr(claim, "state", "")),
            eligible_actions=eligible_actions,
            actions=actions,
        )


class MultiLevelRetriever:
    """分层记忆检索器

    根据层级过滤和排序记忆。
    """

    def __init__(
        self,
        include_session: bool = False,
        include_working: bool = True,
        include_long_term: bool = True,
    ) -> None:
        self.include_session = include_session
        self.include_working = include_working
        self.include_long_term = include_long_term

    def filter_by_level(self, claims: list[TClaim]) -> list[TClaim]:
        """按层级过滤 Claims"""
        allowed_levels = set()
        if self.include_session:
            allowed_levels.add("session")
        if self.include_working:
            allowed_levels.add("working")
        if self.include_long_term:
            allowed_levels.add("long_term")

        return [c for c in claims if c.memory_level in allowed_levels]

    def sort_by_relevance(self, claims: list[TClaim]) -> list[TClaim]:
        """按相关性排序：long_term > working > session，同层级按访问次数"""
        level_priority = {"long_term": 3, "working": 2, "session": 1}

        return sorted(
            claims,
            key=lambda c: (level_priority.get(c.memory_level, 0), c.access_count),
            reverse=True,
        )


@dataclass
class MaintenanceCycleResult:
    """Single-shot maintenance cycle summary."""

    promoted: list[dict[str, object]]
    demoted: list[dict[str, object]]
    skipped: list[dict[str, object]]
    session_expired: int

    @property
    def total_changed(self) -> int:
        return len(self.promoted) + len(self.demoted) + self.session_expired

    def to_dict(self) -> dict[str, object]:
        return {
            "promoted_count": len(self.promoted),
            "demoted_count": len(self.demoted),
            "skipped_count": len(self.skipped),
            "session_expired": self.session_expired,
            "total_changed": self.total_changed,
            "promoted": self.promoted,
            "demoted": self.demoted,
            "skipped": self.skipped,
        }


def run_maintenance_cycle(
    *,
    claim_store: ClaimStore,
    session_memory_store: SessionMemoryStore,
    manager: MemoryLevelManager | None = None,
    now_iso: str | None = None,
    promote_limit: int = 200,
    demote_limit: int = 200,
) -> MaintenanceCycleResult:
    """Single-shot maintenance: promote + demote + session expire.

    Args:
        claim_store: ClaimStore with list_promotion_candidates /
            list_stale_for_demotion / set_memory_level
        session_memory_store: SessionMemoryStore with cleanup_expired
        manager: MemoryLevelManager (default if None)
        now_iso: current time in ISO format (default utc_now_iso)
        promote_limit: max candidates for promotion
        demote_limit: max candidates for demotion

    Returns:
        MaintenanceCycleResult with promoted/demoted/skipped/session_expired counts
    """
    if manager is None:
        manager = MemoryLevelManager()
    if now_iso is None:
        from openeternal.utils.time import utc_now_iso as _utc_now_iso

        now_iso = _utc_now_iso()

    promoted: list[dict[str, object]] = []
    demoted: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []

    # Phase 1: promote
    promote_candidates = claim_store.list_promotion_candidates(
        promote_after_accesses=manager.policy.promote_after_accesses,
        promote_after_days=manager.policy.promote_after_days,
        min_confidence_for_promote=manager.policy.min_confidence_for_promote,
        now_iso=now_iso,
        limit=promote_limit,
    )

    # Collect batch updates for promotion
    promote_updates: list[tuple[str, str, str, dict[str, object] | None, str | None]] = []

    for row in promote_candidates:
        inspection = manager.inspect_claim(row, now_iso=now_iso)
        promote_action = inspection.actions["promote"]
        demote_action = inspection.actions["demote"]

        if not promote_action.eligible or demote_action.eligible:
            skipped.append(
                {
                    "claim_id": row.id,
                    "reason": "not_eligible"
                    if not promote_action.eligible
                    else "demote_also_eligible",
                    "phase": "promote",
                }
            )
            continue

        target_level = promote_action.suggested_next_level
        if target_level is None:
            skipped.append({"claim_id": row.id, "reason": "no_higher_level", "phase": "promote"})
            continue

        decision_basis = (
            {"matched_on": promote_action.decision_basis.matched_on}
            if promote_action.decision_basis
            else None
        )
        promote_updates.append(
            (
                row.id,
                target_level,
                "maintenance_cycle_promote",
                decision_basis,  # type: ignore[arg-type]
                getattr(row, "promoted_from", None),
            )
        )

    # Apply batch promotion
    if promote_updates:
        _apply_batch_level_changes(
            claim_store,
            promote_updates,
            triggered_by="maintenance_cycle",
            results_out=promoted,
            skipped_out=skipped,
            phase="promote",
        )

    # Phase 2: demote stale working
    demote_candidates = claim_store.list_stale_for_demotion(
        days_since_access=manager.policy.demote_after_days_no_access,
        now_iso=now_iso,
        limit=demote_limit,
    )

    # Collect batch updates for demotion
    demote_updates: list[tuple[str, str, str, dict[str, object] | None, str | None]] = []

    for row in demote_candidates:
        inspection = manager.inspect_claim(row, now_iso=now_iso)
        demote_action = inspection.actions["demote"]
        promote_action = inspection.actions["promote"]

        if not demote_action.eligible or promote_action.eligible:
            skipped.append(
                {
                    "claim_id": row.id,
                    "reason": "not_eligible"
                    if not demote_action.eligible
                    else "promote_also_eligible",
                    "phase": "demote",
                }
            )
            continue

        target_level = demote_action.suggested_next_level
        if target_level is None:
            skipped.append({"claim_id": row.id, "reason": "no_lower_level", "phase": "demote"})
            continue

        decision_basis = (
            {"matched_on": demote_action.decision_basis.matched_on}
            if demote_action.decision_basis
            else None
        )
        demote_updates.append(
            (
                row.id,
                target_level,
                "maintenance_cycle_demote",
                decision_basis,  # type: ignore[arg-type]
                getattr(row, "promoted_from", None),
            )
        )

    # Apply batch demotion
    if demote_updates:
        _apply_batch_level_changes(
            claim_store,
            demote_updates,
            triggered_by="maintenance_cycle",
            results_out=demoted,
            skipped_out=skipped,
            phase="demote",
        )

    # Phase 3: session expire
    session_expired = session_memory_store.cleanup_expired()

    return MaintenanceCycleResult(
        promoted=promoted,
        demoted=demoted,
        skipped=skipped,
        session_expired=session_expired,
    )


def _apply_batch_level_changes(
    claim_store: ClaimStore,
    updates: list[tuple[str, str, str, dict[str, object] | None, str | None]],
    *,
    triggered_by: str,
    results_out: list[dict[str, object]],
    skipped_out: list[dict[str, object]],
    phase: str,
) -> None:
    """Apply memory level changes in a batched fashion.

    Uses set_memory_level for each claim (preserving per-row business logic
    and transition logging), but defers the flush to the end to reduce I/O.
    """
    for claim_id, new_level, reason, decision_basis, promoted_from in updates:
        try:
            result = claim_store.set_memory_level(
                claim_id,
                new_level=new_level,
                reason=reason,
                triggered_by=triggered_by,
                decision_basis=decision_basis,
                promoted_from=promoted_from,
            )
        except Exception as exc:
            skipped_out.append(
                {
                    "claim_id": claim_id,
                    "reason": f"error: {exc}",
                    "phase": phase,
                }
            )
            continue
        if result.changed:
            results_out.append(
                {
                    "claim_id": claim_id,
                    "from_level": result.previous_level,
                    "to_level": result.current_level,
                }
            )
