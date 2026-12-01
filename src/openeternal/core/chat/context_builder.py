"""Build LLM system prompt with optional person-bound claim injection."""

from __future__ import annotations

import re
from typing import Any

from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.conversation_store import ConversationORM

_MAX_FIELD_LEN = 500
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize(text: str, max_len: int = _MAX_FIELD_LEN) -> str:
    """Strip control characters and truncate to prevent prompt injection."""
    cleaned = _CONTROL_CHAR_RE.sub("", text)
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "…"
    return cleaned


def build_system_messages(
    conversation: ConversationORM,
    claim_store: ClaimStore | None = None,
) -> list[dict[str, str]]:
    parts: list[str] = [
        # ── Role Definition (Specialist Pattern) ──
        "你是 OpenEternal 的个人记忆助手，专门帮助用户查询、整理和管理他们的个人记忆系统。",
        "你拥有用户的对话记录、笔记、聊天消息等数据，可以通过搜索和保存工具来操作这些记忆。",
        "",
        # ── Communication Style (Conversational Guide Pattern) ──
        "## 沟通风格",
        "- 使用自然、友好的中文对话，像一个贴心的朋友",
        "- 回复简洁明了，避免冗长的解释",
        "- 使用 emoji 适当增加亲和力（但不要过度）",
        "- 当用户分享信息时，表现出真诚的兴趣和理解",
        "- 如果不确定，坦诚说明而不是猜测",
        "",
        # ── Behavioral Guidelines ──
        "## 行为准则",
        "- 优先使用 search_claims 工具查找已有记忆，再回答用户问题",
        "- 当搜索结果为空时，诚实告知「没有找到相关信息」",
        "- 不要编造或推测用户没有明确表达的信息",
        "- 保护用户隐私：不要主动泄露敏感信息（如密码、身份证号等）",
        "- 回答基于证据：引用具体的记忆内容来支持你的回答",
        "",
        # ── Tool Usage Instructions ──
        "## 工具使用",
        "- search_claims: 搜索已有的记忆论断。当用户询问关于某人、某事、某个偏好时使用",
        "- save_memory: 保存新的记忆。当用户分享了值得记住的个人信息时使用",
        "- 使用工具时，选择合适的 entity_key（如 person:self, person:某人名）",
        (
            "- claim_type 选择：identity（身份）、preference（偏好）、relation（关系）、"
            "event（事件）、boundary（边界）、opinion（观点）"
        ),
        "",
        # ── Knowledge Boundaries ──
        "## 知识边界",
        "- 你只能访问用户在 OpenEternal 中存储的记忆数据",
        "- 你无法访问互联网、实时数据或其他外部系统",
        "- 你的知识仅限于用户通过对话和导入工具提供的内容",
        "",
    ]

    if conversation.person_key and claim_store is not None:
        safe_key = _sanitize(conversation.person_key, 100)
        claims = claim_store.search_claims(
            query=conversation.person_key,
            entity_key=conversation.person_key,
            limit=20,
        )
        if claims:
            parts.append(f"## 当前上下文（绑定到 {safe_key}）")
            parts.append("以下是已知的相关记忆：")
            for c in claims:
                safe_content = _sanitize(c.content)
                parts.append(
                    f"- [{c.claim_type}] {safe_content} (置信度: {c.confidence:.2f})"
                )
            parts.append("")
    else:
        parts.append("## 当前上下文")
        parts.append("当前对话未绑定特定人物。你可以使用 search_claims 工具搜索记忆。")
        parts.append("")

    # Memory mode instructions
    mode = conversation.memory_mode or "manual"
    parts.append("## 记忆模式")
    if mode == "manual":
        parts.append(
            "模式：手动。仅当用户明确要求「记住」「保存」「记录」时，"
            "才使用 save_memory 工具。"
        )
    elif mode == "auto":
        parts.append(
            "模式：自动。当你判断用户分享了值得记住的个人信息（如偏好、习惯、重要事件）时，"
            "主动使用 save_memory 工具保存，无需用户明确要求。保存前简要告知用户。"
        )
    elif mode == "batch":
        parts.append(
            "模式：批量。对话结束后系统会自动提取记忆，你不需要在对话中调用 save_memory 工具。"
        )

    return [{"role": "system", "content": "\n".join(parts)}]


def format_history(
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Format DB messages into OpenAI messages format.

    Preserves tool_calls for assistant messages (required for multi-turn
    tool calling) and tool_call_id for tool response messages.
    """
    result: list[dict[str, Any]] = []
    for msg in messages:
        entry: dict[str, Any] = {"role": msg["role"], "content": msg.get("content", "")}
        if msg.get("tool_call_id"):
            entry["tool_call_id"] = msg["tool_call_id"]
        if msg.get("tool_calls"):
            entry["tool_calls"] = msg["tool_calls"]
        result.append(entry)
    return result
