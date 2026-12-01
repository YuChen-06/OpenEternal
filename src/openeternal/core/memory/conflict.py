"""Conflict Resolver - 冲突解决

参考文档：
- plan-hallucination-prevention.md:461-639
- plan-loop-optimizations.md:260-310
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from typing import TYPE_CHECKING

from openeternal.core.memory.model import Claim, ClaimState
from openeternal.utils.time import utc_now_iso

if TYPE_CHECKING:
    from openeternal.infrastructure.db.claim_store import ClaimStore


class ResolutionStrategy(str, Enum):
    """冲突解决策略

    参考：plan-hallucination-prevention.md:480-520
    """

    REINFORCE = "REINFORCE"  # 强化：新 Claim 与旧 Claim 一致，提升置信度
    UPDATE = "UPDATE"  # 更新：新 Claim 替代旧 Claim
    ANNOTATE = "ANNOTATE"  # 注解：新旧 Claim 互补，添加注解
    FLAG = "FLAG"  # 标记：无法自动解决，等待人工确认
    REJECT = "REJECT"  # 拒绝：新 Claim 置信度过低


# Audit logger callback: (entity_key, old_claim_id, new_claim_id, resolution, reason)
AuditLogger = Callable[[str, str | None, str, "ResolutionStrategy", str], None]


@dataclass
class ConflictInfo:
    """冲突信息"""

    entity_key: str
    old_claim: Claim | None
    new_claim: Claim
    is_contradictory: bool
    suggested_strategy: ResolutionStrategy


@dataclass
class ResolutionResult:
    """解决结果"""

    strategy: ResolutionStrategy
    old_claim_id: str | None
    new_claim_id: str
    reason: str
    success: bool


class ConflictResolver:
    """冲突解决器

    检测并解决 Claim 之间的冲突。
    """

    def __init__(
        self,
        claim_store: ClaimStore,
        *,
        audit_logger: AuditLogger | None = None,
    ) -> None:
        self._store = claim_store
        self._audit_logger = audit_logger

    def detect_conflict(self, new_claim: Claim) -> ConflictInfo | None:
        """检测新 Claim 是否与已有 Claim 冲突

        Args:
            new_claim: 新抽取的 Claim

        Returns:
            ConflictInfo 如果存在冲突，否则 None
        """
        # 获取相同 entity_key 的活跃 Claim
        existing_orms = self._store.get_active_by_entity_key(new_claim.entity_key)

        if not existing_orms:
            return None

        # 取最新的一个进行比较
        latest_orm = existing_orms[0]
        old_claim = Claim(
            id=latest_orm.id,
            claim_type=latest_orm.claim_type,
            entity_key=latest_orm.entity_key,
            content=latest_orm.content,
            confidence=latest_orm.confidence,
            evidence_ids=tuple(latest_orm.evidence_ids_list()),
            state=latest_orm.state,
            created_at=latest_orm.created_at,
            superseded_by=latest_orm.superseded_by,
            metadata_json=latest_orm.metadata_dict(),
            memory_level=latest_orm.memory_level,
            last_accessed_at=latest_orm.last_accessed_at or "",
            access_count=latest_orm.access_count,
            expires_at=latest_orm.expires_at,
            promoted_from=latest_orm.promoted_from,
        )

        # 判断是否矛盾
        is_contradictory = self._is_contradictory(old_claim, new_claim)

        # 建议解决策略
        strategy = self._suggest_strategy(old_claim, new_claim, is_contradictory)

        return ConflictInfo(
            entity_key=new_claim.entity_key,
            old_claim=old_claim,
            new_claim=new_claim,
            is_contradictory=is_contradictory,
            suggested_strategy=strategy,
        )

    def resolve(self, conflict: ConflictInfo) -> ResolutionResult:
        """解决冲突

        Args:
            conflict: 冲突信息

        Returns:
            ResolutionResult
        """
        strategy = conflict.suggested_strategy
        old_claim = conflict.old_claim
        new_claim = conflict.new_claim

        if strategy == ResolutionStrategy.REINFORCE:
            # 强化：提升新 Claim 的置信度
            return self._handle_reinforce(old_claim, new_claim)

        elif strategy == ResolutionStrategy.UPDATE:
            # 更新：旧 Claim 标记为 superseded
            return self._handle_update(old_claim, new_claim)

        elif strategy == ResolutionStrategy.ANNOTATE:
            # 注解：保留两者，添加关联
            return self._handle_annotate(old_claim, new_claim)

        elif strategy == ResolutionStrategy.FLAG:
            # 标记：新 Claim 标记为 flagged
            return self._handle_flag(old_claim, new_claim)

        elif strategy == ResolutionStrategy.REJECT:
            # 拒绝：不写入新 Claim
            return self._handle_reject(old_claim, new_claim)

        return ResolutionResult(
            strategy=strategy,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="Unknown strategy",
            success=False,
        )

    def _is_contradictory(self, old_claim: Claim, new_claim: Claim) -> bool:
        """判断两个 Claim 是否矛盾

        MVP 使用简单规则，后续可引入 LLM 判断。
        """
        # 不同 claim_type 通常不矛盾
        if old_claim.claim_type != new_claim.claim_type:
            return False

        # 简单关键词矛盾检测
        from openeternal.core.memory.negation import is_contradictory_by_negation

        return is_contradictory_by_negation(old_claim.content, new_claim.content)

    def _suggest_strategy(
        self,
        old_claim: Claim | None,
        new_claim: Claim,
        is_contradictory: bool,
    ) -> ResolutionStrategy:
        """建议解决策略"""
        if old_claim is None:
            return ResolutionStrategy.REINFORCE  # 无冲突

        # 矛盾情况
        if is_contradictory:
            # 新 Claim 置信度更高 → UPDATE
            if new_claim.confidence > old_claim.confidence + 0.1:
                return ResolutionStrategy.UPDATE
            # 新 Claim 置信度较低 → FLAG
            elif new_claim.confidence < old_claim.confidence - 0.1:
                return ResolutionStrategy.FLAG
            # 置信度接近 → FLAG（需人工判断）
            else:
                return ResolutionStrategy.FLAG

        # 不矛盾情况
        # 内容相似 → REINFORCE（但 preference/opinion 演化用 UPDATE）
        if self._is_similar(old_claim.content, new_claim.content):
            if new_claim.claim_type in ("preference", "opinion"):
                return ResolutionStrategy.UPDATE
            return ResolutionStrategy.REINFORCE

        # 内容互补 → ANNOTATE
        return ResolutionStrategy.ANNOTATE

    def _is_similar(self, content1: str, content2: str) -> bool:
        """简单相似度判断（支持中文）"""
        words1 = set(self._tokenize(content1.lower()))
        words2 = set(self._tokenize(content2.lower()))

        if not words1 or not words2:
            return False

        overlap = len(words1 & words2)
        min_len = min(len(words1), len(words2))

        return overlap / min_len > 0.5

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """简单分词：英文按空格，中文按字符 + bigram。"""
        tokens: list[str] = []
        buf = ""
        for ch in text:
            if ch.isascii() and ch.isalpha():
                buf += ch
            else:
                if buf:
                    tokens.append(buf)
                    buf = ""
                if "一" <= ch <= "鿿":
                    tokens.append(ch)
        if buf:
            tokens.append(buf)
        # 生成中文 bigram
        cjk = [t for t in tokens if len(t) == 1]
        for i in range(len(cjk) - 1):
            tokens.append(cjk[i] + cjk[i + 1])
        return tokens

    def _handle_reinforce(self, old_claim: Claim | None, new_claim: Claim) -> ResolutionResult:
        """处理 REINFORCE 策略"""
        # 提升新 Claim 的置信度（加权平均）
        if old_claim:
            reinforced_confidence = min(
                1.0,
                (old_claim.confidence + new_claim.confidence) / 2 + 0.1,
            )
        else:
            reinforced_confidence = new_claim.confidence

        # 创建强化后的 Claim（保留所有字段）
        reinforced_claim = replace(
            new_claim,
            confidence=reinforced_confidence,
            evidence_ids=tuple(
                set(new_claim.evidence_ids + (old_claim.evidence_ids if old_claim else ()))
            ),
            state=ClaimState.ACTIVE.value,
            superseded_by=None,
            metadata_json={
                **(new_claim.metadata_json or {}),
                "reinforced_from": old_claim.id if old_claim else None,
            },
        )

        self._store.insert(reinforced_claim)
        if old_claim:
            self._store.update_state(old_claim.id, ClaimState.SUPERSEDED.value, reinforced_claim.id)
        self._log_audit(
            new_claim.entity_key,
            old_claim.id if old_claim else None,
            new_claim.id,
            ResolutionStrategy.REINFORCE,
            "Content reinforced",
        )

        return ResolutionResult(
            strategy=ResolutionStrategy.REINFORCE,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="Content reinforced with existing claim",
            success=True,
        )

    def _handle_update(self, old_claim: Claim | None, new_claim: Claim) -> ResolutionResult:
        """处理 UPDATE 策略"""
        # 将旧 Claim 标记为 superseded
        if old_claim:
            self._store.update_state(old_claim.id, ClaimState.SUPERSEDED.value, new_claim.id)

        # 插入新 Claim
        self._store.insert(new_claim)
        self._log_audit(
            new_claim.entity_key,
            old_claim.id if old_claim else None,
            new_claim.id,
            ResolutionStrategy.UPDATE,
            "Old claim superseded by new claim with higher confidence",
        )

        return ResolutionResult(
            strategy=ResolutionStrategy.UPDATE,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="Old claim superseded by new claim",
            success=True,
        )

    def _handle_annotate(self, old_claim: Claim | None, new_claim: Claim) -> ResolutionResult:
        """处理 ANNOTATE 策略"""
        # 保留两者，添加关联注解（保留所有字段）
        annotated_claim = replace(
            new_claim,
            state=ClaimState.ACTIVE.value,
            superseded_by=None,
            metadata_json={
                **(new_claim.metadata_json or {}),
                "related_claim": old_claim.id if old_claim else None,
                "relation_type": "complementary",
            },
        )

        self._store.insert(annotated_claim)
        self._log_audit(
            new_claim.entity_key,
            old_claim.id if old_claim else None,
            new_claim.id,
            ResolutionStrategy.ANNOTATE,
            "Claims are complementary",
        )

        return ResolutionResult(
            strategy=ResolutionStrategy.ANNOTATE,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="Claims are complementary, both preserved",
            success=True,
        )

    def _handle_flag(self, old_claim: Claim | None, new_claim: Claim) -> ResolutionResult:
        """处理 FLAG 策略"""
        # 新 Claim 标记为 flagged（保留所有字段）
        flagged_claim = replace(
            new_claim,
            state=ClaimState.FLAGGED.value,
            superseded_by=None,
            metadata_json={
                **(new_claim.metadata_json or {}),
                "conflict_with": old_claim.id if old_claim else None,
                "flag_reason": "contradictory_claims_need_review",
            },
        )

        self._store.insert(flagged_claim)
        self._log_audit(
            new_claim.entity_key,
            old_claim.id if old_claim else None,
            new_claim.id,
            ResolutionStrategy.FLAG,
            "Conflicting claims need manual review",
        )

        return ResolutionResult(
            strategy=ResolutionStrategy.FLAG,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="Conflicting claims need manual review",
            success=True,
        )

    def _handle_reject(self, old_claim: Claim | None, new_claim: Claim) -> ResolutionResult:
        """处理 REJECT 策略"""
        # 不写入新 Claim，仅记录审计日志
        self._log_audit(
            new_claim.entity_key,
            old_claim.id if old_claim else None,
            new_claim.id,
            ResolutionStrategy.REJECT,
            "New claim rejected due to low confidence",
        )

        return ResolutionResult(
            strategy=ResolutionStrategy.REJECT,
            old_claim_id=old_claim.id if old_claim else None,
            new_claim_id=new_claim.id,
            reason="New claim rejected due to low confidence",
            success=False,  # 未写入
        )

    def _log_audit(
        self,
        entity_key: str,
        old_claim_id: str | None,
        new_claim_id: str,
        resolution: ResolutionStrategy,
        reason: str,
    ) -> None:
        """记录审计日志"""
        if self._audit_logger:
            self._audit_logger(entity_key, old_claim_id, new_claim_id, resolution, reason)
            return

        from openeternal.core.evidence.factory import generate_evidence_id
        from openeternal.infrastructure.db.models import ConflictAuditORM

        audit = ConflictAuditORM(
            id=generate_evidence_id(),
            entity_key=entity_key,
            old_claim_id=old_claim_id,
            new_claim_id=new_claim_id,
            resolution=resolution.value,
            reason=reason,
            created_at=utc_now_iso(),
        )
        self._store.insert_conflict_audit(audit)
