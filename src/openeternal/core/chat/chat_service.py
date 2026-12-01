"""Chat service — main conversation loop with LLM + tool calling."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

from loguru import logger
from sqlalchemy.orm import Session

from openeternal.core.chat.context_builder import build_system_messages, format_history
from openeternal.core.chat.tools import TOOL_DEFINITIONS, execute_tool
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.conversation_store import ConversationStore
from openeternal.infrastructure.db.models import ConversationORM
from openeternal.infrastructure.llm.gateway import LLMGateway

MAX_TOOL_ROUNDS = 5


@dataclass
class ChatResult:
    conversation_id: str
    message_id: str
    content: str
    tool_calls_made: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class StreamEvent:
    # text_delta | tool_call_start | tool_result | message_complete | error
    type: str
    content: str = ""
    tool_name: str = ""
    tool_call_id: str = ""
    tool_result: str = ""
    message_id: str = ""


@dataclass(frozen=True)
class ChatSettingsOverride:
    """Per-message LLM overrides from the frontend settings panel."""

    model: str | None = None
    system_prompt: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class ChatService:
    def __init__(
        self,
        session: Session,
        gateway: LLMGateway,
    ) -> None:
        self._session = session
        self._gateway = gateway
        self._conv_store = ConversationStore(session)
        self._claim_store = ClaimStore(session)

    def _build_messages(
        self,
        conversation_id: str,
        conversation: ConversationORM,
        settings: ChatSettingsOverride | None = None,
    ) -> list[dict[str, Any]]:
        """Build the full message list (system + history) for a conversation.

        System prompt overrides via *settings.system_prompt* are intentionally
        ignored — the system prompt is the server's trust boundary and must not
        be replaceable by client-supplied strings.
        """
        system_msgs = build_system_messages(conversation, self._claim_store)

        if settings and settings.system_prompt:
            logger.warning("System prompt override ignored (security)")

        recent = self._conv_store.get_recent_messages(conversation_id, limit=20)
        history = format_history(
            [
                {
                    "role": m.role,
                    "content": m.content,
                    "tool_call_id": m.tool_call_id,
                    "tool_calls": m.tool_calls_list() if m.tool_calls else None,
                }
                for m in recent
            ]
        )
        return system_msgs + history

    async def send_message(
        self,
        conversation_id: str,
        user_message: str,
        settings: ChatSettingsOverride | None = None,
        files: list[str] | None = None,
    ) -> ChatResult:
        conversation = self._conv_store.get_conversation(conversation_id)
        if conversation is None:
            raise ValueError(f"Conversation not found: {conversation_id}")

        # Save user message
        self._conv_store.add_message(conversation_id, "user", user_message, files=files)

        # Build context
        messages = self._build_messages(conversation_id, conversation, settings)

        # Resolve per-message overrides for the LLM gateway calls
        kwargs: dict[str, Any] = {}
        if settings:
            if settings.temperature is not None:
                kwargs["temperature"] = settings.temperature
            if settings.max_tokens is not None:
                kwargs["max_tokens"] = settings.max_tokens

        # LLM loop with tool calling
        tool_calls_log: list[dict[str, Any]] = []
        for _round in range(MAX_TOOL_ROUNDS):
            response = await self._gateway.generate_chat(messages, tools=TOOL_DEFINITIONS, **kwargs)

            if not response.tool_calls:
                # No tool calls — save and return
                assistant_msg = self._conv_store.add_message(
                    conversation_id, "assistant", response.content
                )
                return ChatResult(
                    conversation_id=conversation_id,
                    message_id=assistant_msg.id,
                    content=response.content,
                    tool_calls_made=tool_calls_log,
                )

            # Has tool calls — save assistant message with tool_calls
            tc_dicts = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": tc.arguments,
                    },
                }
                for tc in response.tool_calls
            ]
            self._conv_store.add_message(
                conversation_id,
                "assistant",
                response.content or "",
                tool_calls=tc_dicts,
            )

            # Add assistant message to context
            messages.append(
                {
                    "role": "assistant",
                    "content": response.content or "",
                    "tool_calls": tc_dicts,  # type: ignore[dict-item]
                }
            )

            # Execute each tool call
            for tc in response.tool_calls:
                result_str = execute_tool(self._session, tc.name, tc.arguments)
                tool_calls_log.append(
                    {
                        "name": tc.name,
                        "arguments": tc.arguments,
                        "result": result_str,
                    }
                )
                self._conv_store.add_message(
                    conversation_id,
                    "tool",
                    result_str,
                    tool_call_id=tc.id,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_str,
                    }
                )

        # Max rounds exceeded — save a fallback message
        fallback = "抱歉，工具调用轮次过多，请简化您的问题。"
        fallback_msg = self._conv_store.add_message(conversation_id, "assistant", fallback)
        return ChatResult(
            conversation_id=conversation_id,
            message_id=fallback_msg.id,
            content=fallback,
            tool_calls_made=tool_calls_log,
        )

    async def send_message_stream(
        self,
        conversation_id: str,
        user_message: str,
        settings: ChatSettingsOverride | None = None,
        files: list[str] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream chat response with tool-calling support.

        Yields StreamEvent objects:
        - text_delta: incremental text content
        - tool_call_start: a tool call has begun
        - tool_result: a tool call completed
        - message_complete: final message saved to DB

        *settings* allows per-message overrides for model, system prompt,
        temperature, and max tokens from the frontend settings panel.
        """
        conversation = self._conv_store.get_conversation(conversation_id)
        if conversation is None:
            raise ValueError(f"Conversation not found: {conversation_id}")

        self._conv_store.add_message(conversation_id, "user", user_message, files=files)

        messages = self._build_messages(conversation_id, conversation, settings)

        tool_calls_log: list[dict[str, Any]] = []

        # Resolve per-message overrides for the LLM gateway calls
        kwargs: dict[str, Any] = {}
        if settings:
            if settings.temperature is not None:
                kwargs["temperature"] = settings.temperature
            if settings.max_tokens is not None:
                kwargs["max_tokens"] = settings.max_tokens

        for _round in range(MAX_TOOL_ROUNDS):
            accumulated_text = ""
            pending_tool_calls: dict[int, dict[str, Any]] = {}
            finish_reason: str | None = None

            async for chunk in self._gateway.generate_chat_stream(
                messages, tools=TOOL_DEFINITIONS, **kwargs
            ):
                if chunk.delta_text:
                    accumulated_text += chunk.delta_text
                    yield StreamEvent(type="text_delta", content=chunk.delta_text)

                if chunk.tool_call_delta is not None:
                    tc = chunk.tool_call_delta
                    if tc.id is not None:
                        pending_tool_calls[tc.index] = {
                            "id": tc.id,
                            "name": tc.name or "",
                            "arguments_parts": [],
                        }
                        yield StreamEvent(
                            type="tool_call_start",
                            tool_name=tc.name or "",
                            tool_call_id=tc.id,
                        )
                    if tc.index in pending_tool_calls:
                        pending_tool_calls[tc.index]["arguments_parts"].append(tc.arguments_delta)

                if chunk.finish_reason is not None:
                    finish_reason = chunk.finish_reason
                    break

            if finish_reason == "stop" or not pending_tool_calls:
                assistant_msg = self._conv_store.add_message(
                    conversation_id, "assistant", accumulated_text
                )
                yield StreamEvent(type="message_complete", message_id=assistant_msg.id)
                return

            if finish_reason == "tool_calls" and pending_tool_calls:
                tc_dicts = []
                for idx in sorted(pending_tool_calls.keys()):
                    tc_info = pending_tool_calls[idx]
                    full_args = "".join(tc_info["arguments_parts"])
                    tc_dicts.append(
                        {
                            "id": tc_info["id"],
                            "type": "function",
                            "function": {
                                "name": tc_info["name"],
                                "arguments": full_args,
                            },
                        }
                    )

                self._conv_store.add_message(
                    conversation_id,
                    "assistant",
                    accumulated_text or "",
                    tool_calls=tc_dicts,
                )
                messages.append(
                    {
                        "role": "assistant",
                        "content": accumulated_text or "",
                        "tool_calls": tc_dicts,  # type: ignore[dict-item]
                    }
                )

                for tc_dict in tc_dicts:
                    tc_name = tc_dict["function"]["name"]
                    tc_args = tc_dict["function"]["arguments"]
                    tc_id = tc_dict["id"]
                    result_str = execute_tool(self._session, tc_name, tc_args)
                    tool_calls_log.append(
                        {
                            "name": tc_name,
                            "arguments": tc_args,
                            "result": result_str,
                        }
                    )
                    self._conv_store.add_message(
                        conversation_id,
                        "tool",
                        result_str,
                        tool_call_id=tc_id,
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": result_str,
                        }
                    )
                    yield StreamEvent(
                        type="tool_result",
                        tool_name=tc_name,
                        tool_call_id=tc_id,
                        tool_result=result_str,
                    )

        fallback = "抱歉，工具调用轮次过多，请简化您的问题。"
        fallback_msg = self._conv_store.add_message(conversation_id, "assistant", fallback)
        yield StreamEvent(type="text_delta", content=fallback)
        yield StreamEvent(type="message_complete", message_id=fallback_msg.id)
