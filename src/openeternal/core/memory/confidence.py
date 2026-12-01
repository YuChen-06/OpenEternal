"""Confidence Evaluator - 置信度评估

参考文档：
- plan-hallucination-prevention.md:188-323
- plan-memory-extraction-optimized.md
"""

from __future__ import annotations

from dataclasses import dataclass

from openeternal.core.evidence.model import Evidence
from openeternal.core.memory.model import Claim, get_confidence_tier
from openeternal.core.memory.source_reliability import get_source_reliability


@dataclass
class ConfidenceFactors:
    """置信度评估因子

    参考：plan-hallucination-prevention.md:188-220
    """

    evidence_quality: float  # Evidence 来源可信度 (0.0-1.0)
    extraction_confidence: float  # LLM 自评估置信度 (0.0-1.0)
    temporal_freshness: float  # 时间新鲜度 (0.0-1.0)
    consistency_score: float  # 与已有 Claim 的一致性 (0.0-1.0)
    corroboration_bonus: float = 0.0  # 多条 Evidence 交叉验证加成 (0.0-1.0)
    source_reliability: float = 0.5  # 来源可靠性历史得分 (0.0-1.0)

    def weighted_sum(self) -> float:
        """加权求和"""
        # 权重配置（可调整）— 6 factors, total = 1.0
        weights = {
            "evidence_quality": 0.15,
            "extraction_confidence": 0.25,
            "temporal_freshness": 0.10,
            "consistency_score": 0.15,
            "corroboration_bonus": 0.25,
            "source_reliability": 0.10,
        }
        return (
            self.evidence_quality * weights["evidence_quality"]
            + self.extraction_confidence * weights["extraction_confidence"]
            + self.temporal_freshness * weights["temporal_freshness"]
            + self.consistency_score * weights["consistency_score"]
            + self.corroboration_bonus * weights["corroboration_bonus"]
            + self.source_reliability * weights["source_reliability"]
        )


@dataclass
class EvaluationResult:
    """评估结果"""

    confidence: float
    tier: str  # PASS / REVIEW / REJECT
    factors: ConfidenceFactors
    should_reject: bool


class ConfidenceEvaluator:
    """置信度评估器

    综合多维度因子评估 Claim 的置信度。
    """

    # Evidence 类型到质量分数的映射
    EVIDENCE_QUALITY_SCORES: dict[str, float] = {
        "chat_text": 0.95,  # 对话记录最直接
        "obsidian": 0.85,  # 笔记较可靠
        "image": 0.7,  # 图片元数据可能有误差
        "video": 0.7,  # 视频同上
        "chat_emoji": 0.3,  # emoji 信息量低
    }

    def __init__(
        self,
        *,
        default_consistency: float = 0.8,
        freshness_half_life_days: float = 365.0,  # 一年半衰期
    ) -> None:
        self._default_consistency = default_consistency
        self._freshness_half_life = freshness_half_life_days

    def evaluate(
        self,
        claim: Claim,
        evidence: Evidence,
        existing_claims: list[Claim] | None = None,
    ) -> EvaluationResult:
        """评估 Claim 置信度

        Args:
            claim: 待评估的 Claim
            evidence: 关联的 Evidence
            existing_claims: 已有的相关 Claim（用于一致性检查）

        Returns:
            EvaluationResult
        """
        factors = ConfidenceFactors(
            evidence_quality=self._calc_evidence_quality(evidence),
            extraction_confidence=claim.confidence,
            temporal_freshness=self._calc_temporal_freshness(evidence),
            consistency_score=self._calc_consistency(claim, existing_claims),
            corroboration_bonus=self._calc_corroboration_bonus(claim.evidence_ids),
            source_reliability=self._calc_source_reliability(evidence),
        )

        confidence = factors.weighted_sum()
        tier = get_confidence_tier(claim.claim_type, confidence)

        return EvaluationResult(
            confidence=confidence,
            tier=tier,
            factors=factors,
            should_reject=(tier == "REJECT"),
        )

    def _calc_evidence_quality(self, evidence: Evidence) -> float:
        """计算 Evidence 质量分数"""
        base_score = self.EVIDENCE_QUALITY_SCORES.get(evidence.type, 0.5)

        # 根据元数据完整性调整
        metadata = evidence.metadata_json
        if isinstance(metadata, dict):
            # 有完整元数据则加分
            if metadata.get("meta"):
                base_score = min(1.0, base_score + 0.1)
            # 有解析错误则扣分
            if metadata.get("parse_error"):
                base_score = max(0.0, base_score - 0.2)

        return base_score

    def _calc_temporal_freshness(self, evidence: Evidence) -> float:
        """计算时间新鲜度

        使用指数衰减模型：
        freshness = 2^(-age / half_life)
        """
        from datetime import datetime, timezone

        from openeternal.utils.time import parse_iso_utc

        try:
            captured = parse_iso_utc(evidence.captured_at)
            now = datetime.now(timezone.utc)
            age_days = (now - captured).days if captured else 0
        except (ValueError, TypeError):
            age_days = 0

        # 指数衰减
        freshness = 2 ** (-age_days / self._freshness_half_life)
        return max(0.1, min(1.0, freshness))  # 限制在 [0.1, 1.0]

    def _calc_consistency(self, claim: Claim, existing_claims: list[Claim] | None) -> float:
        """计算与已有 Claim 的一致性"""
        if not existing_claims:
            return self._default_consistency

        # 检查是否有相同 entity_key 的 Claim
        same_entity_claims = [c for c in existing_claims if c.entity_key == claim.entity_key]

        if not same_entity_claims:
            return self._default_consistency

        # 简单一致性检查：内容相似度
        # MVP 阶段使用简化逻辑，后续可引入语义相似度
        for existing in same_entity_claims:
            if self._is_contradictory(claim.content, existing.content):
                return 0.3  # 矛盾时降低一致性分数

        return 0.9  # 有相同 entity_key 但不矛盾，提高一致性分数

    def _is_contradictory(self, content1: str, content2: str) -> bool:
        """简单矛盾检测

        使用否定词不对称检测：当一方包含否定词而另一方不包含时，
        认为可能存在矛盾。后续可引入 LLM 判断或语义相似度。
        """
        from openeternal.core.memory.negation import is_contradictory_by_negation

        return is_contradictory_by_negation(content1, content2)

    @staticmethod
    def _calc_corroboration_bonus(evidence_ids: tuple[str, ...]) -> float:
        """计算多 Evidence 交叉验证加成。

        Formula: min(1.0, 0.3 + 0.1 * max(0, n - 1))
        - 0 evidence -> 0.3
        - 1 evidence -> 0.3
        - 2 evidence -> 0.4
        - 3 evidence -> 0.5
        - 8 evidence -> 1.00 (capped)
        """
        n = len(evidence_ids)
        return min(1.0, 0.3 + 0.1 * max(0, n - 1))

    @staticmethod
    def _calc_source_reliability(evidence: Evidence) -> float:
        """获取 Evidence 来源的历史可靠性得分。

        Uses the module-level ``get_source_reliability`` lookup which
        defaults to 0.5 for unknown sources.
        """
        return get_source_reliability(evidence.source)


def adjust_confidence_by_tier(claim: Claim, evaluation: EvaluationResult) -> Claim:
    """根据评估结果调整 Claim 的置信度和状态

    返回新的 Claim 对象（Claim 是不可变的）。
    """
    new_state = claim.state

    if evaluation.tier == "PASS":
        new_state = "active"
    elif evaluation.tier == "REVIEW":
        new_state = "flagged"
    elif evaluation.tier == "REJECT":
        new_state = "flagged"  # 拒绝的也标记为 flagged，等待人工确认

    return Claim(
        id=claim.id,
        claim_type=claim.claim_type,
        entity_key=claim.entity_key,
        content=claim.content,
        confidence=evaluation.confidence,  # 使用评估后的置信度
        evidence_ids=claim.evidence_ids,
        state=new_state,
        created_at=claim.created_at,
        superseded_by=claim.superseded_by,
        metadata_json={
            **(claim.metadata_json or {}),
            "evaluation_factors": {
                "evidence_quality": evaluation.factors.evidence_quality,
                "extraction_confidence": evaluation.factors.extraction_confidence,
                "temporal_freshness": evaluation.factors.temporal_freshness,
                "consistency_score": evaluation.factors.consistency_score,
                "corroboration_bonus": evaluation.factors.corroboration_bonus,
                "source_reliability": evaluation.factors.source_reliability,
            },
        },
        memory_level=claim.memory_level,
        last_accessed_at=claim.last_accessed_at,
        access_count=claim.access_count,
        expires_at=claim.expires_at,
        promoted_from=claim.promoted_from,
    )
