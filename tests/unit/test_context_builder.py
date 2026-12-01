"""Tests for core.chat.context_builder — system prompt and history formatting."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from openeternal.core.chat.context_builder import _sanitize, build_system_messages, format_history
from openeternal.infrastructure.db.conversation_store import ConversationStore
from openeternal.infrastructure.db.models import Base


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


class TestSanitize:
    def test_strips_control_characters(self) -> None:
        assert _sanitize("hello\x00world") == "helloworld"

    def test_truncates_long_text(self) -> None:
        result = _sanitize("a" * 600, max_len=500)
        assert len(result) == 501  # 500 + "…"
        assert result.endswith("…")

    def test_preserves_normal_text(self) -> None:
        assert _sanitize("hello world") == "hello world"

    def test_preserves_newlines_and_tabs(self) -> None:
        assert _sanitize("hello\nworld\t!") == "hello\nworld\t!"


class TestBuildSystemMessages:
    def test_basic_prompt_without_person(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test")
        msgs = build_system_messages(conv)
        assert len(msgs) == 1
        assert msgs[0]["role"] == "system"
        assert "记忆助手" in msgs[0]["content"]

    def test_manual_mode_instruction(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", memory_mode="manual")
        msgs = build_system_messages(conv)
        assert "手动" in msgs[0]["content"]

    def test_auto_mode_instruction(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", memory_mode="auto")
        msgs = build_system_messages(conv)
        assert "自动" in msgs[0]["content"]

    def test_batch_mode_instruction(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", memory_mode="batch")
        msgs = build_system_messages(conv)
        assert "批量" in msgs[0]["content"]

    def test_person_key_without_claims(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", person_key="person:mom")
        claim_store = MagicMock()
        claim_store.search_claims.return_value = []
        msgs = build_system_messages(conv, claim_store)
        # No claims injected, just basic prompt
        assert "记忆助手" in msgs[0]["content"]

    def test_person_key_with_claims(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", person_key="person:mom")
        mock_claim = MagicMock()
        mock_claim.claim_type = "preference"
        mock_claim.content = "喜欢养花"
        mock_claim.confidence = 0.85
        claim_store = MagicMock()
        claim_store.search_claims.return_value = [mock_claim]
        msgs = build_system_messages(conv, claim_store)
        content = msgs[0]["content"]
        assert "person:mom" in content
        assert "喜欢养花" in content
        assert "0.85" in content

    def test_sanitizes_person_key_in_prompt(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test", person_key="person:test\x00injection")
        claim_store = MagicMock()
        claim_store.search_claims.return_value = []
        msgs = build_system_messages(conv, claim_store)
        assert "\x00" not in msgs[0]["content"]


class TestFormatHistory:
    def test_basic_messages(self) -> None:
        messages = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
        result = format_history(messages)
        assert len(result) == 2
        assert result[0]["role"] == "user"
        assert result[0]["content"] == "hello"
        assert result[1]["role"] == "assistant"

    def test_preserves_tool_call_id(self) -> None:
        messages = [
            {"role": "tool", "content": "result", "tool_call_id": "tc_1"},
        ]
        result = format_history(messages)
        assert result[0]["tool_call_id"] == "tc_1"

    def test_preserves_tool_calls_for_assistant(self) -> None:
        tool_calls = [{"id": "tc_1", "type": "function", "function": {"name": "search_claims", "arguments": "{}"}}]
        messages = [
            {"role": "assistant", "content": "", "tool_calls": tool_calls},
        ]
        result = format_history(messages)
        assert "tool_calls" in result[0]
        assert result[0]["tool_calls"] == tool_calls

    def test_no_tool_calls_key_when_absent(self) -> None:
        messages = [
            {"role": "user", "content": "hello"},
        ]
        result = format_history(messages)
        assert "tool_calls" not in result[0]

    def test_empty_messages(self) -> None:
        assert format_history([]) == []
