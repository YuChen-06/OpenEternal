"""Tests for core.chat — chat service with mocked LLM gateway."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from openeternal.core.chat.chat_service import ChatService
from openeternal.core.chat.tools import execute_save_memory, execute_search_claims
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.conversation_store import ConversationStore
from openeternal.infrastructure.db.models import Base
from openeternal.infrastructure.llm.gateway import ChatChunk, ChatResponse, ToolCall, ToolCallDelta
from openeternal.utils.ids import uuid7_str
from openeternal.utils.time import utc_now_iso


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


def _mock_gateway(*responses: ChatResponse):
    gw = MagicMock()
    gw.generate_chat = AsyncMock(side_effect=list(responses))
    return gw


def _assistant_response(content: str) -> ChatResponse:
    return ChatResponse(content=content, tool_calls=(), raw={})


def _tool_call_response(tool_calls: tuple[ToolCall, ...], content: str = "") -> ChatResponse:
    return ChatResponse(content=content, tool_calls=tool_calls, raw={})


class TestSendMessage:
    @pytest.mark.asyncio
    async def test_simple_response(self, db_session: Session) -> None:
        conv_store = ConversationStore(db_session)
        conv = conv_store.create_conversation("test")
        gw = _mock_gateway(_assistant_response("你好！"))

        service = ChatService(db_session, gw)
        result = await service.send_message(conv.id, "你好")

        assert result.content == "你好！"
        assert result.tool_calls_made == []
        messages = conv_store.get_messages(conv.id)
        assert len(messages) == 2  # user + assistant
        assert messages[0].role == "user"
        assert messages[0].content == "你好"
        assert messages[1].role == "assistant"
        assert messages[1].content == "你好！"

    @pytest.mark.asyncio
    async def test_tool_call_loop(self, db_session: Session) -> None:
        conv_store = ConversationStore(db_session)
        conv = conv_store.create_conversation("test")

        # First response: tool call; second: final answer
        tc = ToolCall(id="tc_1", name="search_claims", arguments='{"query": "妈妈"}')
        gw = _mock_gateway(
            _tool_call_response((tc,)),
            _assistant_response("根据记忆，你妈妈喜欢养花。"),
        )

        service = ChatService(db_session, gw)
        result = await service.send_message(conv.id, "我妈喜欢什么")

        assert result.content == "根据记忆，你妈妈喜欢养花。"
        assert len(result.tool_calls_made) == 1
        assert result.tool_calls_made[0]["name"] == "search_claims"

        messages = conv_store.get_messages(conv.id)
        roles = [m.role for m in messages]
        # Messages share the same second timestamp; uuid7 id tiebreaker
        # doesn't guarantee insertion order, so check multiset.
        assert sorted(roles) == ["assistant", "assistant", "tool", "user"]

    @pytest.mark.asyncio
    async def test_save_memory_tool(self, db_session: Session) -> None:
        conv_store = ConversationStore(db_session)
        conv = conv_store.create_conversation("test")

        tc = ToolCall(
            id="tc_1",
            name="save_memory",
            arguments='{"content": "妈妈喜欢养花", "claim_type": "preference", "entity_key": "person:mom"}',
        )
        gw = _mock_gateway(
            _tool_call_response((tc,)),
            _assistant_response("已记住你妈妈喜欢养花。"),
        )

        service = ChatService(db_session, gw)
        result = await service.send_message(conv.id, "我妈喜欢养花")

        assert result.content == "已记住你妈妈喜欢养花。"
        assert len(result.tool_calls_made) == 1
        assert result.tool_calls_made[0]["name"] == "save_memory"
        # Verify claim was saved
        claims = ClaimStore(db_session).search_claims("养花")
        assert len(claims) >= 1

    @pytest.mark.asyncio
    async def test_conversation_not_found(self, db_session: Session) -> None:
        gw = _mock_gateway()
        service = ChatService(db_session, gw)
        with pytest.raises(ValueError, match="Conversation not found"):
            await service.send_message("nonexistent", "hello")

    @pytest.mark.asyncio
    async def test_max_tool_rounds(self, db_session: Session) -> None:
        conv_store = ConversationStore(db_session)
        conv = conv_store.create_conversation("test")

        # Always return a tool call to exhaust rounds
        tc = ToolCall(id="tc_loop", name="search_claims", arguments='{"query": "x"}')
        gw = _mock_gateway(*[_tool_call_response((tc,))] * 6)

        service = ChatService(db_session, gw)
        result = await service.send_message(conv.id, "test")

        assert "工具调用轮次过多" in result.content


class TestToolExecutors:
    def test_search_claims(self, db_session: Session) -> None:
        store = ClaimStore(db_session)
        from openeternal.core.memory.model import Claim
        store.insert(Claim(
            id=uuid7_str(), claim_type="preference", entity_key="person:mom",
            content="喜欢养花", confidence=0.8, evidence_ids=("chat:memory",),
            created_at=utc_now_iso(),
        ))
        result = execute_search_claims(db_session, {"query": "养花"})
        import json
        parsed = json.loads(result)
        assert len(parsed) >= 1
        assert parsed[0]["content"] == "喜欢养花"

    def test_save_memory(self, db_session: Session) -> None:
        result = execute_save_memory(db_session, {
            "content": "喜欢咖啡",
            "claim_type": "preference",
            "entity_key": "person:self",
            "confidence": 0.9,
        })
        import json
        parsed = json.loads(result)
        assert parsed["saved"] is True
        assert parsed["claim_id"]


class TestExecuteTool:
    def test_unknown_tool(self, db_session: Session) -> None:
        import json

        from openeternal.core.chat.tools import execute_tool
        result = execute_tool(db_session, "nonexistent_tool", "{}")
        parsed = json.loads(result)
        assert "Unknown tool" in parsed["error"]

    def test_invalid_json_arguments(self, db_session: Session) -> None:
        import json

        from openeternal.core.chat.tools import execute_tool
        result = execute_tool(db_session, "search_claims", "not json")
        parsed = json.loads(result)
        assert "Invalid JSON" in parsed["error"]

    def test_invalid_json_arguments_truncated(self, db_session: Session) -> None:
        import json

        from openeternal.core.chat.tools import execute_tool
        long_args = "x" * 300
        result = execute_tool(db_session, "search_claims", long_args)
        parsed = json.loads(result)
        assert "…" in parsed["error"]
        assert len(parsed["error"]) < 300

    def test_execution_error_sanitized(self, db_session: Session) -> None:
        import json

        from openeternal.core.chat.tools import execute_tool
        # Missing required field should cause an error
        result = execute_tool(db_session, "save_memory", '{"content": "test"}')
        parsed = json.loads(result)
        assert "error" in parsed
        # Should not leak raw exception details
        assert "KeyError" not in parsed["error"] or "Tool execution failed" in parsed["error"]


class TestSendMessageStream:
    """Tests for ChatService.send_message_stream()."""

    @pytest.mark.asyncio
    async def test_stream_simple_response(self, db_session: Session) -> None:
        """Streaming text-only response yields text_delta + message_complete."""
        store = ConversationStore(db_session)
        conv = store.create_conversation(title="test")

        async def _fake_stream(*_a, **_kw):  # type: ignore[no-untyped-def]
            from openeternal.infrastructure.llm.gateway import ChatChunk

            yield ChatChunk(
                delta_text="Hello ", tool_call_delta=None,
                finish_reason=None, raw={},
            )
            yield ChatChunk(
                delta_text="world", tool_call_delta=None,
                finish_reason=None, raw={},
            )
            yield ChatChunk(
                delta_text="", tool_call_delta=None,
                finish_reason="stop", raw={},
            )

        gw = MagicMock()
        gw.generate_chat_stream = MagicMock(return_value=_fake_stream())

        service = ChatService(db_session, gw)
        events = []
        async for event in service.send_message_stream(conv.id, "hi"):
            events.append(event)

        types = [e.type for e in events]
        assert types == ["text_delta", "text_delta", "message_complete"]
        assert events[0].content == "Hello "
        assert events[1].content == "world"
        assert events[2].message_id  # message was saved

    @pytest.mark.asyncio
    async def test_stream_conversation_not_found(self, db_session: Session) -> None:
        """Streaming with invalid conversation raises ValueError."""
        gw = MagicMock()
        service = ChatService(db_session, gw)

        with pytest.raises(ValueError, match="not found"):
            async for _ in service.send_message_stream("bad-id", "hi"):
                pass

    @pytest.mark.asyncio
    async def test_stream_with_tool_call(self, db_session: Session) -> None:
        """Streaming with tool call yields tool_call_start, tool_result, then text."""
        store = ConversationStore(db_session)
        conv = store.create_conversation(title="test")

        round1_chunks = [
            ChatChunk(
                delta_text="", tool_call_delta=ToolCallDelta(
                    index=0, id="tc-1", name="search_claims",
                    arguments_delta='{"query": "test"}',
                ),
                finish_reason=None, raw={},
            ),
            ChatChunk(
                delta_text="", tool_call_delta=None,
                finish_reason="tool_calls", raw={},
            ),
        ]

        round2_chunks = [
            ChatChunk(
                delta_text="Done!", tool_call_delta=None,
                finish_reason="stop", raw={},
            ),
        ]

        call_count = 0

        def _make_stream(*_a, **_kw):  # type: ignore[no-untyped-def]
            nonlocal call_count
            call_count += 1

            async def _gen():
                chunks = round1_chunks if call_count == 1 else round2_chunks
                for c in chunks:
                    yield c

            return _gen()

        gw = MagicMock()
        gw.generate_chat_stream = MagicMock(side_effect=_make_stream)

        service = ChatService(db_session, gw)
        events = []
        async for event in service.send_message_stream(conv.id, "search"):
            events.append(event)

        types = [e.type for e in events]
        assert "tool_call_start" in types
        assert "tool_result" in types
        assert "text_delta" in types
        assert "message_complete" in types

        tool_start = next(e for e in events if e.type == "tool_call_start")
        assert tool_start.tool_name == "search_claims"

    @pytest.mark.asyncio
    async def test_stream_fallback_max_rounds(self, db_session: Session) -> None:
        """Exceeding MAX_TOOL_ROUNDS yields fallback text."""
        store = ConversationStore(db_session)
        conv = store.create_conversation(title="test")

        def _make_stream(*_a, **_kw):  # type: ignore[no-untyped-def]
            async def _gen():
                yield ChatChunk(
                    delta_text="", tool_call_delta=ToolCallDelta(
                        index=0, id="tc-x", name="search_claims",
                        arguments_delta="{}",
                    ),
                    finish_reason=None, raw={},
                )
                yield ChatChunk(
                    delta_text="", tool_call_delta=None,
                    finish_reason="tool_calls", raw={},
                )

            return _gen()

        gw = MagicMock()
        gw.generate_chat_stream = MagicMock(side_effect=_make_stream)

        service = ChatService(db_session, gw)
        events = []
        async for event in service.send_message_stream(conv.id, "loop"):
            events.append(event)

        # Should have many tool_call_start + tool_result pairs, then fallback
        message_complete = [e for e in events if e.type == "message_complete"]
        assert len(message_complete) == 1
        text_deltas = [e for e in events if e.type == "text_delta"]
        assert any("工具调用轮次过多" in e.content for e in text_deltas)
