"""Conversation Store - 对话与消息持久化层"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.models import ConversationORM, MessageORM
from openeternal.utils.ids import uuid7_str
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso


class ConversationStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_conversation(
        self,
        title: str,
        person_key: str | None = None,
        memory_mode: str = "manual",
    ) -> ConversationORM:
        now = utc_now_iso()
        conv = ConversationORM(
            id=uuid7_str(),
            title=title,
            person_key=person_key,
            memory_mode=memory_mode,
            created_at=now,
            updated_at=now,
        )
        self._session.add(conv)
        self._session.flush()
        return conv

    def get_conversation(self, conversation_id: str) -> ConversationORM | None:
        return self._session.get(ConversationORM, conversation_id)

    def list_conversations(
        self,
        person_key: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConversationORM]:
        stmt = select(ConversationORM).order_by(
            ConversationORM.is_pinned.desc(),
            ConversationORM.updated_at.desc(),
        )
        if person_key is not None:
            stmt = stmt.where(ConversationORM.person_key == person_key)
        stmt = stmt.limit(limit).offset(offset)
        return list(self._session.execute(stmt).scalars().all())

    def list_conversations_with_stats(
        self,
        person_key: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return conversations enriched with message_count and last_message_preview."""
        stmt = select(ConversationORM).order_by(
            ConversationORM.is_pinned.desc(),
            ConversationORM.updated_at.desc(),
        )
        if person_key is not None:
            stmt = stmt.where(ConversationORM.person_key == person_key)
        stmt = stmt.limit(limit).offset(offset)
        convs = list(self._session.execute(stmt).scalars().all())

        if not convs:
            return []

        conv_ids = [c.id for c in convs]

        # Batch message counts
        count_rows = self._session.execute(
            select(
                MessageORM.conversation_id,
                func.count(MessageORM.id).label("cnt"),
            )
            .where(MessageORM.conversation_id.in_(conv_ids))
            .group_by(MessageORM.conversation_id)
        ).all()
        counts = {row.conversation_id: row.cnt for row in count_rows}

        # Batch last messages (one per conversation)
        last_msg_rows = self._session.execute(
            select(
                MessageORM.conversation_id,
                MessageORM.content,
            )
            .where(
                MessageORM.conversation_id.in_(conv_ids),
                MessageORM.role.in_(["user", "assistant"]),
            )
            .order_by(MessageORM.created_at.desc(), literal_column("message.rowid").desc())
        ).all()
        last_msgs: dict[str, str] = {}
        for row in last_msg_rows:
            if row.conversation_id not in last_msgs:
                last_msgs[row.conversation_id] = row.content

        return [
            {
                "id": conv.id,
                "title": conv.title,
                "person_key": conv.person_key,
                "memory_mode": conv.memory_mode,
                "is_pinned": conv.is_pinned,
                "created_at": conv.created_at,
                "updated_at": conv.updated_at,
                "message_count": counts.get(conv.id, 0),
                "last_message_preview": (last_msgs.get(conv.id, "") or "")[:30],
            }
            for conv in convs
        ]

    def update_conversation(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        memory_mode: str | None = None,
        is_pinned: bool | None = None,
    ) -> ConversationORM | None:
        conv = self.get_conversation(conversation_id)
        if conv is None:
            return None
        if title is not None:
            conv.title = title
        if memory_mode is not None:
            conv.memory_mode = memory_mode
        if is_pinned is not None:
            conv.is_pinned = is_pinned
        conv.updated_at = utc_now_iso()
        self._session.flush()
        return conv

    def delete_conversation(self, conversation_id: str) -> bool:
        conv = self.get_conversation(conversation_id)
        if conv is None:
            return False
        self._session.delete(conv)
        self._session.flush()
        return True

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        tool_calls: list[dict[str, Any]] | None = None,
        tool_call_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        files: list[str] | None = None,
    ) -> MessageORM:
        now = utc_now_iso()
        conv = self.get_conversation(conversation_id)
        if conv is None:
            raise ValueError(f"Conversation not found: {conversation_id}")
        msg = MessageORM(
            id=uuid7_str(),
            conversation_id=conversation_id,
            role=role,
            content=content,
            tool_calls=json_dumps(tool_calls) if tool_calls else None,
            tool_call_id=tool_call_id,
            metadata_json=json_dumps(metadata or {}),
            files_json=json_dumps(files) if files else None,
            created_at=now,
        )
        self._session.add(msg)
        conv.updated_at = now
        self._session.flush()
        return msg

    def get_messages(
        self,
        conversation_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MessageORM]:
        stmt = (
            select(MessageORM)
            .where(MessageORM.conversation_id == conversation_id)
            .order_by(MessageORM.created_at.asc(), literal_column("message.rowid").asc())
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(stmt).scalars().all())

    def get_recent_messages(
        self,
        conversation_id: str,
        limit: int = 20,
    ) -> list[MessageORM]:
        """获取最近 N 条消息（按时间倒序，调用方需 reverse）"""
        stmt = (
            select(MessageORM)
            .where(MessageORM.conversation_id == conversation_id)
            .order_by(MessageORM.created_at.desc(), literal_column("message.rowid").desc())
            .limit(limit)
        )
        return list(reversed(self._session.execute(stmt).scalars().all()))
