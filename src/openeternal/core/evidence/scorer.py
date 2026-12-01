"""Evidence Scorer — 零成本 evidence 质量评分

在发送到 LLM 之前，用 heuristic 过滤掉无价值 evidence。
参考：plan-extraction-filtering-optimization.md Phase 1.1
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from openeternal.core.evidence.model import Evidence

# 内容长度阈值
MIN_CONTENT_LENGTH = 30

# 证据类型权重（匹配实际 type 字符串）
TYPE_WEIGHTS: dict[str, float] = {
    # 高价值：自然语言文本
    "chat_text": 1.0,
    "obsidian": 0.9,
    "text": 0.9,
    # 中等：有上下文的媒体
    "chat_quote": 0.7,
    "chat_link": 0.6,
    "chat_location": 0.6,
    "chat_card": 0.5,
    # 低价值：媒体元数据
    "image": 0.3,
    "video": 0.3,
    "chat_image": 0.3,
    "chat_video": 0.3,
    "chat_voice": 0.3,
    # 极低：无文本内容
    "chat_emoji": 0.1,
    "chat_animated_emoji": 0.1,
    "chat_system": 0.1,
    "chat_app": 0.3,
    "chat_mini_program": 0.3,
}
DEFAULT_TYPE_WEIGHT = 0.5

# 空内容/占位符模式
_EMPTY_CONTENT_RE = re.compile(r"^\s*$")
_MEDIA_PLACEHOLDER_RE = re.compile(
    r"^(image file|video file|audio file|media file|no text content)",
    re.IGNORECASE,
)

# 实体提及模式（人名/地名/日期）
_ENTITY_MENTION_RE = re.compile(
    r"[一-鿿]{1,4}(?:老师|同学|先生|女士|哥|姐|弟|妹|爸|妈|父|母|叔|婶|舅|姑|姨)"
    r"|@\w+"
    r"|\d{4}[-/年]\d{1,2}[-/月]\d{1,2}"
    r"|(?:周[一二三四五六日天]|星期[一二三四五六日天]|明天|昨天|今天|后天|大后天)",
)

# 观点/偏好标记词
_OPINION_MARKERS = re.compile(
    r"(?:我觉得|我认为|我喜欢|我不喜欢|我讨厌|我偏爱|我更|我想要|我不想要|"
    r"always|never|prefer|hate|love|think|believe|want|need|like|dislike|"
    r"应该|必须|绝对|永远|从不|特别|非常|比较|有点|稍微)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EvidenceScore:
    """Evidence 质量评分结果"""

    evidence_id: str
    score: float  # 0.0-1.0
    reason: str  # 跳过原因或评分依据
    should_extract: bool


class EvidenceScorer:
    """零成本 evidence 质量评分，决定是否值得发送到 LLM。

    评分规则（按优先级）：
    1. 内容为空/纯空白/占位符 → score=0.0, skip
    2. 内容长度 < MIN_CONTENT_LENGTH → score=0.0, skip
    3. 证据类型权重（基础分）
    4. 内容长度 bonus（100+ chars → +0.2, 500+ chars → +0.3）
    5. 包含实体提及 → +0.1
    6. 包含观点/偏好标记词 → +0.1
    """

    def __init__(
        self,
        *,
        min_content_length: int = MIN_CONTENT_LENGTH,
        type_weights: dict[str, float] | None = None,
    ) -> None:
        self._min_content_length = min_content_length
        self._type_weights = type_weights or TYPE_WEIGHTS

    def score(self, evidence: Evidence) -> EvidenceScore:
        """对单个 evidence 评分"""
        content = evidence.content or ""
        evidence_type = evidence.type or ""

        # Rule 1: 空内容/占位符
        if _EMPTY_CONTENT_RE.match(content):
            return EvidenceScore(
                evidence_id=evidence.id,
                score=0.0,
                reason="empty_content",
                should_extract=False,
            )
        if _MEDIA_PLACEHOLDER_RE.match(content):
            return EvidenceScore(
                evidence_id=evidence.id,
                score=0.0,
                reason="media_placeholder",
                should_extract=False,
            )

        # Rule 2: 内容长度
        content_len = len(content.strip())
        if content_len < self._min_content_length:
            return EvidenceScore(
                evidence_id=evidence.id,
                score=0.0,
                reason=f"content_too_short:{content_len}",
                should_extract=False,
            )

        # Rule 3: 类型权重（基础分）
        type_weight = self._type_weights.get(evidence_type, DEFAULT_TYPE_WEIGHT)
        score = type_weight

        # Rule 4: 内容长度 bonus
        if content_len >= 500:
            score += 0.3
        elif content_len >= 100:
            score += 0.2

        # Rule 5: 实体提及
        if _ENTITY_MENTION_RE.search(content):
            score += 0.1

        # Rule 6: 观点/偏好标记词
        if _OPINION_MARKERS.search(content):
            score += 0.1

        # 归一化到 0.0-1.0
        score = min(1.0, score)

        return EvidenceScore(
            evidence_id=evidence.id,
            score=score,
            reason=f"type={evidence_type},len={content_len}",
            should_extract=True,
        )

    def score_many(
        self,
        evidences: list[Evidence],
        *,
        min_score: float = 0.0,
    ) -> tuple[list[EvidenceScore], list[Evidence]]:
        """批量评分，返回 (scores, extractable_evidences)。

        Args:
            evidences: 待评分的 evidence 列表
            min_score: 最低分数阈值，低于此分数的 evidence 不返回

        Returns:
            (所有评分结果, 应提取的 evidence 列表)
        """
        scores: list[EvidenceScore] = []
        extractable: list[Evidence] = []

        for ev in evidences:
            s = self.score(ev)
            scores.append(s)
            if s.should_extract and s.score >= min_score:
                extractable.append(ev)

        return scores, extractable
