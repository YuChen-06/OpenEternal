"""Claim 数据模型 - 结构化记忆结论

参考文档：
- plan-mvp-memory-extraction.md
- plan-hallucination-prevention.md
- plan-loop-optimizations.md
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class ClaimType(str, Enum):
    """Claim 类型枚举"""

    EVENT = "event"  # 事件：特定时间发生的事情
    PREFERENCE = "preference"  # 偏好：用户喜好/习惯
    BOUNDARY = "boundary"  # 边界：用户设定的重要约束
    OPINION = "opinion"  # 观点：用户的看法/态度
    IDENTITY = "identity"  # 身份：关于用户是谁的信息
    RELATION = "relation"  # 关系：用户与他人/事物的关系


class MemoryLevel(str, Enum):
    """记忆层级枚举

    - session: 会话记忆（临时，分钟级）
    - working: 工作记忆（近期活跃，天级）
    - long_term: 长期记忆（持久化，年级）
    """

    SESSION = "session"
    WORKING = "working"
    LONG_TERM = "long_term"


class ClaimState(str, Enum):
    """Claim 状态枚举

    参考：plan-hallucination-prevention.md:554-639
    """

    ACTIVE = "active"  # 活跃：当前有效
    SUPERSEDED = "superseded"  # 已替代：被新 Claim 替换
    FLAGGED = "flagged"  # 标记：需要人工审核
    INCORRECT = "incorrect"  # 错误：已确认错误
    OUTDATED = "outdated"  # 过时：时间上已过期


@dataclass(frozen=True)
class Claim:
    """结构化记忆结论

    每个 Claim 必须引用至少一条 Evidence（Evidence-First 原则）。

    Attributes:
        id: UUID v7，时间有序
        claim_type: Claim 类型
        entity_key: 实体键，用于冲突检测（如 "user.location.home"）
        content: 结构化内容（JSON 或自然语言）
        confidence: 置信度 0.0-1.0
        evidence_ids: 引用的 Evidence ID 列表
        state: Claim 状态
        created_at: 创建时间 UTC ISO-8601
        superseded_by: 被哪条 Claim 替代（可选）
        metadata_json: 扩展字段
        memory_level: 记忆层级 (session/working/long_term)，默认 working
        last_accessed_at: 最后访问时间 UTC ISO-8601
        access_count: 访问次数（用于计算热度）
        expires_at: 过期时间（TTL），None 表示永久
        promoted_from: 从哪个 claim id 升级而来
    """

    id: str
    claim_type: str
    entity_key: str
    content: str
    confidence: float
    evidence_ids: tuple[str, ...]
    state: str = ClaimState.ACTIVE.value
    created_at: str = ""
    superseded_by: str | None = None
    metadata_json: dict[str, Any] | None = None
    memory_level: str = "working"  # session|working|long_term
    last_accessed_at: str = ""
    access_count: int = 0
    expires_at: str | None = None
    promoted_from: str | None = None
    last_dream_at: str | None = None

    def __post_init__(self) -> None:
        # 验证 confidence 范围
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence must be in [0.0, 1.0], got {self.confidence}")

        # 验证 evidence_ids 非空（Evidence-First）
        if not self.evidence_ids:
            raise ValueError("evidence_ids must not be empty (Evidence-First constraint)")

        # 验证 state 有效
        valid_states = {s.value for s in ClaimState}
        if self.state not in valid_states:
            raise ValueError(f"invalid state: {self.state}, must be one of {valid_states}")

        # 确保 evidence_ids 是 tuple（frozen dataclass 不应含 mutable list）
        if not isinstance(self.evidence_ids, tuple):
            object.__setattr__(self, "evidence_ids", tuple(self.evidence_ids))


# 置信度阈值配置（参考 plan-hallucination-prevention.md:293-323）
CONFIDENCE_THRESHOLDS: dict[str, dict[str, float]] = {
    ClaimType.EVENT.value: {"pass": 0.8, "review": 0.6, "reject": 0.0},
    ClaimType.PREFERENCE.value: {"pass": 0.7, "review": 0.5, "reject": 0.0},
    ClaimType.BOUNDARY.value: {"pass": 0.9, "review": 0.7, "reject": 0.0},
    ClaimType.OPINION.value: {"pass": 0.6, "review": 0.4, "reject": 0.0},
    ClaimType.IDENTITY.value: {"pass": 0.85, "review": 0.65, "reject": 0.0},
    ClaimType.RELATION.value: {"pass": 0.75, "review": 0.55, "reject": 0.0},
}


def get_confidence_tier(claim_type: str, confidence: float) -> str:
    """根据 claim_type 和 confidence 返回置信度层级

    Returns:
        "PASS": 高置信度，可直接接受
        "REVIEW": 中置信度，需要人工审核
        "REJECT": 低置信度，应拒绝
    """
    thresholds = CONFIDENCE_THRESHOLDS.get(claim_type, CONFIDENCE_THRESHOLDS[ClaimType.EVENT.value])

    if confidence >= thresholds["pass"]:
        return "PASS"
    elif confidence >= thresholds["review"]:
        return "REVIEW"
    else:
        return "REJECT"
