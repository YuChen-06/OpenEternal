"""Tests for core.evidence.scorer — Evidence quality scoring."""

from __future__ import annotations

from openeternal.core.evidence.model import Evidence
from openeternal.core.evidence.scorer import EvidenceScorer


def _make_evidence(
    content: str = "",
    evidence_type: str = "chat_text",
    evidence_id: str = "ev-1",
) -> Evidence:
    return Evidence(
        id=evidence_id,
        content=content,
        source=f"test:{evidence_id}",
        captured_at="2026-01-01T00:00:00Z",
        ingested_at=None,
        type=evidence_type,
        metadata_json={},
    )


class TestEmptyContent:
    """空内容/占位符过滤测试"""

    def test_empty_string(self) -> None:
        scorer = EvidenceScorer()
        result = scorer.score(_make_evidence(content=""))
        assert result.score == 0.0
        assert result.should_extract is False
        assert result.reason == "empty_content"

    def test_whitespace_only(self) -> None:
        scorer = EvidenceScorer()
        result = scorer.score(_make_evidence(content="   \n\t  "))
        assert result.score == 0.0
        assert result.should_extract is False
        assert result.reason == "empty_content"

    def test_media_placeholder(self) -> None:
        scorer = EvidenceScorer()
        for placeholder in [
            "image file IMG_001.jpg",
            "video file VID_001.mp4",
            "audio file REC_001.mp3",
            "no text content - media file",
        ]:
            result = scorer.score(_make_evidence(content=placeholder))
            assert result.score == 0.0, f"Failed for: {placeholder}"
            assert result.should_extract is False


class TestShortContent:
    """短内容过滤测试"""

    def test_below_min_length(self) -> None:
        scorer = EvidenceScorer(min_content_length=30)
        result = scorer.score(_make_evidence(content="ok"))
        assert result.score == 0.0
        assert result.should_extract is False
        assert "content_too_short" in result.reason

    def test_at_min_length(self) -> None:
        scorer = EvidenceScorer(min_content_length=10)
        result = scorer.score(_make_evidence(content="a" * 10))
        assert result.should_extract is True
        assert result.score > 0.0

    def test_custom_min_length(self) -> None:
        scorer = EvidenceScorer(min_content_length=50)
        result = scorer.score(_make_evidence(content="a" * 30))
        assert result.should_extract is False


class TestTypeWeights:
    """证据类型权重测试"""

    def test_chat_text_highest_weight(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="hello world", evidence_type="chat_text"))
        assert result.score >= 1.0

    def test_obsidian_high_weight(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="hello world", evidence_type="obsidian"))
        assert result.score >= 0.9

    def test_image_low_weight(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="hello world", evidence_type="image"))
        assert result.score <= 0.5

    def test_emoji_very_low_weight(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="hello world", evidence_type="chat_emoji"))
        assert result.score <= 0.2

    def test_unknown_type_default_weight(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="hello world", evidence_type="unknown_type"))
        assert 0.4 <= result.score <= 0.6


class TestLengthBonus:
    """内容长度 bonus 测试"""

    def test_long_content_bonus(self) -> None:
        # 使用 image 类型（weight=0.3）避免 cap 在 1.0
        scorer = EvidenceScorer(min_content_length=1)
        short = scorer.score(_make_evidence(content="a" * 50, evidence_type="image"))
        long = scorer.score(_make_evidence(content="a" * 200, evidence_type="image"))
        assert long.score > short.score

    def test_very_long_content_bonus(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        medium = scorer.score(_make_evidence(content="a" * 200, evidence_type="image"))
        very_long = scorer.score(_make_evidence(content="a" * 600, evidence_type="image"))
        assert very_long.score > medium.score


class TestEntityMentions:
    """实体提及检测测试"""

    def test_chinese_name_title(self) -> None:
        # 使用 image 类型避免 cap，使用不含相对日期的字符串
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="天气不错啊", evidence_type="image"))
        with_name = scorer.score(_make_evidence(content="张老师说天气不错", evidence_type="image"))
        assert with_name.score > without.score

    def test_at_mention(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="开会了", evidence_type="image"))
        with_at = scorer.score(_make_evidence(content="@alice 开会了", evidence_type="image"))
        assert with_at.score > without.score

    def test_date_mention(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="有个会议", evidence_type="image"))
        with_date = scorer.score(_make_evidence(content="2026-01-15 有个会议", evidence_type="image"))
        assert with_date.score > without.score

    def test_relative_date(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="开会", evidence_type="image"))
        with_relative = scorer.score(_make_evidence(content="明天开会", evidence_type="image"))
        assert with_relative.score > without.score


class TestOpinionMarkers:
    """观点/偏好标记词测试"""

    def test_chinese_opinion_marker(self) -> None:
        # 使用 image 类型避免 cap
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="这个餐厅", evidence_type="image"))
        with_opinion = scorer.score(_make_evidence(content="我觉得这个餐厅很好", evidence_type="image"))
        assert with_opinion.score > without.score

    def test_english_opinion_marker(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="the restaurant", evidence_type="image"))
        with_opinion = scorer.score(_make_evidence(content="I think the restaurant is good", evidence_type="image"))
        assert with_opinion.score > without.score

    def test_preference_marker(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        without = scorer.score(_make_evidence(content="意大利菜", evidence_type="image"))
        with_pref = scorer.score(_make_evidence(content="我比较喜欢意大利菜", evidence_type="image"))
        assert with_pref.score > without.score


class TestScoreMany:
    """批量评分测试"""

    def test_filters_by_min_score(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        evidences = [
            _make_evidence(content="a" * 100, evidence_type="chat_text", evidence_id="ev-1"),
            _make_evidence(content="hi", evidence_type="chat_emoji", evidence_id="ev-2"),
        ]
        scores, extractable = scorer.score_many(evidences, min_score=0.5)
        assert len(scores) == 2
        assert len(extractable) == 1
        assert extractable[0].id == "ev-1"

    def test_empty_input(self) -> None:
        scorer = EvidenceScorer()
        scores, extractable = scorer.score_many([])
        assert scores == []
        assert extractable == []

    def test_all_filtered(self) -> None:
        scorer = EvidenceScorer(min_content_length=100)
        evidences = [
            _make_evidence(content="short", evidence_id="ev-1"),
        ]
        scores, extractable = scorer.score_many(evidences)
        assert len(scores) == 1
        assert len(extractable) == 0


class TestScoreRange:
    """分数范围测试"""

    def test_score_bounded_0_to_1(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        # 最高可能的分数
        result = scorer.score(_make_evidence(
            content="我觉得张老师明天应该去那个餐厅" * 10,
            evidence_type="chat_text",
        ))
        assert 0.0 <= result.score <= 1.0

    def test_score_never_negative(self) -> None:
        scorer = EvidenceScorer(min_content_length=1)
        result = scorer.score(_make_evidence(content="a", evidence_type="chat_text"))
        assert result.score >= 0.0
