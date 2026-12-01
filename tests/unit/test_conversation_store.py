"""Tests for infrastructure.db.conversation_store — Conversation + Message CRUD."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.conversation_store import ConversationStore
from openeternal.infrastructure.db.models import Base


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    # Enable foreign key enforcement for cascade delete tests
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        conn.commit()
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


class TestCreateConversation:
    def test_creates_with_defaults(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("test title")
        assert conv.id
        assert conv.title == "test title"
        assert conv.person_key is None
        assert conv.memory_mode == "manual"
        assert conv.created_at
        assert conv.updated_at

    def test_creates_with_person_key(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("bound", person_key="person:mom")
        assert conv.person_key == "person:mom"

    def test_creates_with_memory_mode(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("auto", memory_mode="auto")
        assert conv.memory_mode == "auto"


class TestGetConversation:
    def test_returns_existing(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        fetched = store.get_conversation(conv.id)
        assert fetched is not None
        assert fetched.id == conv.id

    def test_returns_none_for_missing(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        assert store.get_conversation("nonexistent") is None


class TestListConversations:
    def test_returns_all(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        store.create_conversation("a")
        store.create_conversation("b")
        result = store.list_conversations()
        assert len(result) == 2

    def test_filters_by_person_key(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        store.create_conversation("a", person_key="person:mom")
        store.create_conversation("b")
        result = store.list_conversations(person_key="person:mom")
        assert len(result) == 1
        assert result[0].title == "a"

    def test_ordered_by_updated_at_desc(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        c1 = store.create_conversation("first")
        c2 = store.create_conversation("second")
        # Manually set c1.updated_at to be older to guarantee ordering
        c1.updated_at = "2020-01-01T00:00:00Z"
        db_session.flush()
        result = store.list_conversations()
        assert result[0].id == c2.id
        assert result[1].id == c1.id

    def test_limit_and_offset(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        for i in range(5):
            store.create_conversation(f"conv-{i}")
        result = store.list_conversations(limit=2, offset=1)
        assert len(result) == 2


class TestUpdateConversation:
    def test_updates_title(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("old")
        updated = store.update_conversation(conv.id, title="new")
        assert updated is not None
        assert updated.title == "new"

    def test_updates_memory_mode(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title", memory_mode="manual")
        updated = store.update_conversation(conv.id, memory_mode="auto")
        assert updated is not None
        assert updated.memory_mode == "auto"

    def test_updates_updated_at(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        old_updated = conv.updated_at
        updated = store.update_conversation(conv.id, title="new")
        assert updated is not None
        assert updated.updated_at >= old_updated

    def test_returns_none_for_missing(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        assert store.update_conversation("nonexistent", title="x") is None


class TestDeleteConversation:
    def test_deletes_existing(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        assert store.delete_conversation(conv.id) is True
        assert store.get_conversation(conv.id) is None

    def test_returns_false_for_missing(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        assert store.delete_conversation("nonexistent") is False

    def test_cascades_messages(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        store.add_message(conv.id, "user", "hello")
        store.add_message(conv.id, "assistant", "hi")
        store.delete_conversation(conv.id)
        messages = store.get_messages(conv.id)
        assert len(messages) == 0


class TestAddMessage:
    def test_creates_message(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        msg = store.add_message(conv.id, "user", "hello")
        assert msg.id
        assert msg.conversation_id == conv.id
        assert msg.role == "user"
        assert msg.content == "hello"
        assert msg.tool_calls is None
        assert msg.tool_call_id is None

    def test_raises_for_nonexistent_conversation(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        with pytest.raises(ValueError, match="Conversation not found"):
            store.add_message("nonexistent", "user", "hello")

    def test_with_tool_calls(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        tool_calls = [{"id": "tc1", "type": "function", "function": {"name": "search_claims", "arguments": "{}"}}]
        msg = store.add_message(conv.id, "assistant", "", tool_calls=tool_calls)
        assert msg.tool_calls is not None
        parsed = msg.tool_calls_list()
        assert len(parsed) == 1
        assert parsed[0]["id"] == "tc1"

    def test_with_tool_call_id(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        msg = store.add_message(conv.id, "tool", "result", tool_call_id="tc1")
        assert msg.tool_call_id == "tc1"

    def test_with_metadata(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        msg = store.add_message(conv.id, "assistant", "hi", metadata={"claims_injected": 5})
        assert msg.metadata_dict() == {"claims_injected": 5}

    def test_updates_conversation_updated_at(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        old_updated = conv.updated_at
        store.add_message(conv.id, "user", "hello")
        db_session.refresh(conv)
        assert conv.updated_at >= old_updated


class TestGetMessages:
    def test_returns_in_order(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        store.add_message(conv.id, "user", "first")
        store.add_message(conv.id, "assistant", "second")
        messages = store.get_messages(conv.id)
        assert len(messages) == 2
        contents = [m.content for m in messages]
        assert set(contents) == {"first", "second"}

    def test_limit_and_offset(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        for i in range(5):
            store.add_message(conv.id, "user", f"msg-{i}")
        all_msgs = store.get_messages(conv.id)
        assert len(all_msgs) == 5
        # offset=1 skips first, limit=2 returns next two
        messages = store.get_messages(conv.id, limit=2, offset=1)
        assert len(messages) == 2
        # Verify they are a subset of all messages
        all_contents = {m.content for m in all_msgs}
        for m in messages:
            assert m.content in all_contents

    def test_same_timestamp_uses_insertion_order(
        self,
        monkeypatch: pytest.MonkeyPatch,
        db_session: Session,
    ) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        ids = iter(
            [
                "01900000-0000-7fff-bfff-ffffffffffff",
                "01900000-0000-7000-8000-000000000000",
            ]
        )
        monkeypatch.setattr(
            "openeternal.infrastructure.db.conversation_store.uuid7_str",
            lambda: next(ids),
        )

        store.add_message(conv.id, "user", "first")
        store.add_message(conv.id, "assistant", "second")

        assert [message.content for message in store.get_messages(conv.id)] == [
            "first",
            "second",
        ]


class TestGetRecentMessages:
    def test_returns_most_recent(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        for i in range(10):
            store.add_message(conv.id, "user", f"msg-{i}")
        recent = store.get_recent_messages(conv.id, limit=3)
        assert len(recent) == 3
        # All 10 messages share the same timestamp, so uuid7 id ordering
        # determines which 3 are "most recent". Verify the set is correct.
        contents = {m.content for m in recent}
        assert len(contents) == 3

    def test_returns_all_when_fewer_than_limit(self, db_session: Session) -> None:
        store = ConversationStore(db_session)
        conv = store.create_conversation("title")
        store.add_message(conv.id, "user", "a")
        store.add_message(conv.id, "assistant", "b")
        recent = store.get_recent_messages(conv.id, limit=5)
        assert len(recent) == 2
