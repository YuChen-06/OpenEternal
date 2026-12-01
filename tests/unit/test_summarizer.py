"""Tests for RecallSummarizer."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from openeternal.core.recall.summarizer import RecallSummarizer

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_card(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "display_name": "Alice",
        "aliases": ["小明"],
        "evidence_count": 10,
        "claim_count": 5,
        "claims": [
            {
                "claim_type": "preference",
                "content": "喜欢喝咖啡",
                "confidence": 0.9,
                "state": "active",
                "evidence_ids": ["e1", "e2"],
                "created_at": "2026-05-01T00:00:00Z",
            },
            {
                "claim_type": "event",
                "content": "昨天去了北京",
                "confidence": 0.6,
                "state": "flagged",
                "evidence_ids": ["e3"],
                "created_at": "2026-05-10T00:00:00Z",
            },
        ],
        "answer_contract": {
            "mode": "grounded",
            "conflict_detected": False,
            "conflict_receipt": None,
            "reason_codes": [],
        },
    }
    base.update(overrides)
    return base


def _make_gateway(response_text: str = "这是一段摘要。") -> Any:
    gw = AsyncMock()
    resp = MagicMock()
    resp.content = response_text
    gw.generate.return_value = resp
    return gw


# ---------------------------------------------------------------------------
# _format_claims
# ---------------------------------------------------------------------------


class TestFormatClaims:
    def test_empty_claims(self) -> None:
        result = RecallSummarizer._format_claims([])
        assert "无 claims" in result

    def test_basic_formatting(self) -> None:
        claims = [
            {"claim_type": "preference", "content": "喜欢咖啡", "confidence": 0.9, "state": "active", "evidence_ids": ["e1"], "created_at": "2026-05-01"},
        ]
        result = RecallSummarizer._format_claims(claims)
        assert "preference" in result
        assert "喜欢咖啡" in result
        assert "90%" in result

    def test_flagged_annotation(self) -> None:
        claims = [
            {"claim_type": "event", "content": "test", "confidence": 0.5, "state": "flagged", "evidence_ids": ["e1"], "created_at": ""},
        ]
        result = RecallSummarizer._format_claims(claims)
        assert "待审核" in result

    def test_superseded_annotation(self) -> None:
        claims = [
            {"claim_type": "event", "content": "test", "confidence": 0.5, "state": "superseded", "evidence_ids": ["e1"], "created_at": ""},
        ]
        result = RecallSummarizer._format_claims(claims)
        assert "已替代" in result

    def test_truncation_at_20(self) -> None:
        claims = [
            {"claim_type": "event", "content": f"claim {i}", "confidence": 0.8, "state": "active", "evidence_ids": [f"e{i}"], "created_at": ""}
            for i in range(25)
        ]
        result = RecallSummarizer._format_claims(claims)
        assert "还有 5 条 claims 未显示" in result
        lines = [line for line in result.split("\n") if line.startswith(("1.", "2."))]
        assert len(lines) <= 21  # 20 claims + 1 truncation notice

    def test_evidence_count_shown(self) -> None:
        claims = [
            {"claim_type": "event", "content": "test", "confidence": 0.8, "state": "active", "evidence_ids": ["e1", "e2", "e3"], "created_at": ""},
        ]
        result = RecallSummarizer._format_claims(claims)
        assert "证据: 3 条" in result


# ---------------------------------------------------------------------------
# _format_conflicts
# ---------------------------------------------------------------------------


class TestFormatConflicts:
    def test_empty_contract(self) -> None:
        result = RecallSummarizer._format_conflicts({})
        assert "无冲突信息" in result

    def test_no_conflict(self) -> None:
        contract = {"conflict_detected": False, "conflict_receipt": None, "reason_codes": []}
        result = RecallSummarizer._format_conflicts(contract)
        assert "未检测到冲突" in result

    def test_conflict_detected_flag_only(self) -> None:
        contract = {"conflict_detected": True, "conflict_receipt": None, "reason_codes": ["CONFLICT_DETECTED"]}
        result = RecallSummarizer._format_conflicts(contract)
        assert "检测到以下冲突" in result
        assert "CONFLICT_DETECTED" in result

    def test_conflict_receipt_singular(self) -> None:
        """Verify bug fix: conflict_receipt (singular dict) is correctly handled."""
        contract = {
            "conflict_detected": True,
            "conflict_receipt": {
                "claim_id": "claim-123",
                "conflict_type": "CONTRADICTS",
                "description": "前后矛盾",
            },
            "reason_codes": [],
        }
        result = RecallSummarizer._format_conflicts(contract)
        assert "claim-123" in result
        assert "CONTRADICTS" in result
        assert "前后矛盾" in result

    def test_conflict_receipt_none(self) -> None:
        contract = {"conflict_detected": False, "conflict_receipt": None}
        result = RecallSummarizer._format_conflicts(contract)
        assert "未检测到冲突" in result


# ---------------------------------------------------------------------------
# _build_prompt
# ---------------------------------------------------------------------------


class TestBuildPrompt:
    def test_prompt_contains_all_sections(self) -> None:
        card = _make_card()
        summarizer = RecallSummarizer(_make_gateway())
        prompt = summarizer._build_prompt(card)
        assert "Alice" in prompt
        assert "小明" in prompt
        assert "喜欢喝咖啡" in prompt
        assert "冲突信息" in prompt

    def test_prompt_with_no_aliases(self) -> None:
        card = _make_card(aliases=[])
        summarizer = RecallSummarizer(_make_gateway())
        prompt = summarizer._build_prompt(card)
        assert "无" in prompt


# ---------------------------------------------------------------------------
# summarize (async)
# ---------------------------------------------------------------------------


class TestSummarize:
    @pytest.mark.asyncio
    async def test_returns_gateway_response(self) -> None:
        gw = _make_gateway("Alice 喜欢咖啡。")
        summarizer = RecallSummarizer(gw)
        result = await summarizer.summarize(_make_card())
        assert result == "Alice 喜欢咖啡。"
        gw.generate.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_cache_hit(self) -> None:
        gw = _make_gateway("should not be called")
        cache = MagicMock()
        cache.get.return_value = "cached summary"
        summarizer = RecallSummarizer(gw, cache=cache)
        result = await summarizer.summarize(_make_card())
        assert result == "cached summary"
        gw.generate.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cache_miss_stores(self) -> None:
        gw = _make_gateway("new summary")
        cache = MagicMock()
        cache.get.return_value = None
        summarizer = RecallSummarizer(gw, cache=cache)
        result = await summarizer.summarize(_make_card())
        assert result == "new summary"
        cache.put.assert_called_once()

    @pytest.mark.asyncio
    async def test_temperature_is_low(self) -> None:
        gw = _make_gateway()
        summarizer = RecallSummarizer(gw)
        await summarizer.summarize(_make_card())
        _, kwargs = gw.generate.call_args
        assert kwargs["temperature"] == 0.3
