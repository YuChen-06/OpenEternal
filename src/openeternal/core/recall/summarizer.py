"""Recall Summarizer — LLM-powered natural language summary of PersonCard data.

Transforms raw recall output (claims, evidence, answer_contract) into
a human-readable summary with source citations and conflict annotations.
"""

from __future__ import annotations

from typing import Any

from openeternal.core.protocols import LLMGatewayLike, LLMResponseCacheLike

SUMMARY_PROMPT_TEMPLATE = """\
你是一个个人记忆助手。根据以下结构化数据，为用户生成一段简洁的自然语言摘要。

## 要求
1. 用中文输出（除非数据内容主要是英文）
2. 按主题分组，不要逐条罗列
3. 对有冲突的 claim 明确标注
4. 在关键信息后标注来源（如 [来源: 聊天记录 2026-01-15]）
5. 置信度低的 claim 用"可能"等词修饰
6. 控制在 300 字以内

## 人物信息
- 姓名: {display_name}
- 别名: {aliases}
- 关联证据数: {evidence_count}
- 关联 claims 数: {claim_count}

## Claims（结构化记忆）
{claims_text}

## 冲突信息
{conflict_text}

## 输出格式
一段连贯的自然语言摘要，按主题组织，包含来源引用。
"""


class RecallSummarizer:
    """LLM-powered recall summarizer.

    Takes PersonCard data and produces a natural language summary.
    """

    def __init__(
        self,
        gateway: LLMGatewayLike,
        *,
        cache: LLMResponseCacheLike | None = None,
    ) -> None:
        self._gateway = gateway
        self._cache = cache

    async def summarize(self, card: dict[str, Any]) -> str:
        """Generate a natural language summary from PersonCard dict."""
        prompt = self._build_prompt(card)

        # Check cache
        if self._cache:
            cached = self._cache.get(prompt)
            if cached:
                return cached

        response = await self._gateway.generate(prompt, temperature=0.3)
        summary = response.content.strip()

        # Store in cache
        if self._cache:
            self._cache.put(prompt, summary)

        return summary

    def _build_prompt(self, card: dict[str, Any]) -> str:
        """Build the summarization prompt from PersonCard data."""
        display_name = card.get("display_name", "Unknown")
        aliases = ", ".join(card.get("aliases", [])) or "无"
        evidence_count = card.get("evidence_count", 0)
        claim_count = card.get("claim_count", 0)

        claims_text = self._format_claims(card.get("claims", []))
        conflict_text = self._format_conflicts(card.get("answer_contract", {}))

        return SUMMARY_PROMPT_TEMPLATE.format(
            display_name=display_name,
            aliases=aliases,
            evidence_count=evidence_count,
            claim_count=claim_count,
            claims_text=claims_text,
            conflict_text=conflict_text,
        )

    @staticmethod
    def _format_claims(claims: list[dict[str, Any]]) -> str:
        """Format claims into a readable list for the prompt."""
        if not claims:
            return "（无 claims）"

        lines: list[str] = []
        for i, c in enumerate(claims[:20], 1):  # Cap at 20 to control prompt size
            claim_type = c.get("claim_type", "unknown")
            content = c.get("content", "")
            confidence = c.get("confidence", 0.0)
            state = c.get("state", "active")
            evidence_ids = c.get("evidence_ids", [])
            created_at = c.get("created_at", "")

            # Format confidence as percentage
            conf_str = f"{confidence:.0%}"

            # State annotation
            state_str = ""
            if state == "flagged":
                state_str = " [待审核]"
            elif state == "superseded":
                state_str = " [已替代]"

            line = f"{i}. [{claim_type}] {content} (置信度: {conf_str}{state_str})"
            if evidence_ids:
                line += f" [证据: {len(evidence_ids)} 条]"
            if created_at:
                line += f" [创建: {created_at[:10]}]"

            lines.append(line)

        if len(claims) > 20:
            lines.append(f"... 还有 {len(claims) - 20} 条 claims 未显示")

        return "\n".join(lines)

    @staticmethod
    def _format_conflicts(answer_contract: dict[str, Any]) -> str:
        """Format conflict information from answer_contract."""
        if not answer_contract:
            return "无冲突信息"

        conflict_detected = answer_contract.get("conflict_detected", False)
        conflict_receipt = answer_contract.get("conflict_receipt")
        reason_codes = answer_contract.get("reason_codes", [])

        conflict_receipts = [conflict_receipt] if conflict_receipt else []

        if not conflict_detected and not conflict_receipts:
            return "未检测到冲突"

        lines: list[str] = []
        if conflict_detected:
            lines.append("检测到以下冲突：")

        for receipt in conflict_receipts[:5]:  # Cap at 5
            claim_id = receipt.get("claim_id", "?")
            conflict_type = receipt.get("conflict_type", "unknown")
            description = receipt.get("description", "")
            lines.append(f"- Claim {claim_id}: {conflict_type} — {description}")

        if reason_codes:
            lines.append(f"原因代码: {', '.join(reason_codes)}")

        if len(conflict_receipts) > 5:
            lines.append(f"... 还有 {len(conflict_receipts) - 5} 条冲突未显示")

        return "\n".join(lines) if lines else "无冲突信息"
