from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# NOTE: Timestamps are stored as ISO 8601 strings, not datetime types.
# This is intentional: SQLite's datetime comparison is lexicographic for ISO strings,
# which is sufficient for our use cases. Changing to datetime types would require
# a migration and is deferred to a future version.

# NOTE: FK constraints are not enforced at the ORM level for claim_relations
# and audit tables. This is intentional: the application layer validates
# referential integrity, and adding FKs would require careful migration planning
# to handle existing orphaned records.


class Base(DeclarativeBase):
    pass


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    """Parse a JSON string into a dict, returning error info on failure."""
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {"_parse_error": True, "raw": raw}


def _parse_json_dict_or_none(raw: str | None) -> dict[str, Any] | None:
    """Parse a JSON string into a dict, returning None for non-dict or empty."""
    try:
        payload = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return {"_parse_error": True, "raw": raw}
    return payload if isinstance(payload, dict) else None


class EvidenceORM(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        Index("ix_evidence_type_captured_at", "type", "captured_at"),
        Index("ix_evidence_source_type", "source", "type"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String, unique=True, index=True)
    captured_at: Mapped[str] = mapped_column(String, index=True)
    ingested_at: Mapped[str | None] = mapped_column(String, nullable=True)
    type: Mapped[str] = mapped_column(String)
    metadata_json: Mapped[str] = mapped_column(Text)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[str | None] = mapped_column(String, nullable=True)

    def metadata_dict(self) -> dict[str, Any]:
        return _parse_json_dict(self.metadata_json)


class ClaimORM(Base):
    """Claim ORM 模型 - 结构化记忆结论

    参考：plan-mvp-memory-extraction.md, plan-multi-level-memory.md
    """

    __tablename__ = "claim"
    __table_args__ = (Index("ix_claim_entity_key_confidence", "entity_key", "confidence"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    claim_type: Mapped[str] = mapped_column(String, index=True, nullable=False)
    entity_key: Mapped[str] = mapped_column(String, index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_ids: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array
    state: Mapped[str] = mapped_column(String, default="active", nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    superseded_by: Mapped[str | None] = mapped_column(String, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Temporal fact versioning
    valid_from: Mapped[str | None] = mapped_column(String, nullable=True)
    valid_to: Mapped[str | None] = mapped_column(String, nullable=True)

    # Multi-Level Memory 字段（plan-multi-level-memory.md）
    memory_level: Mapped[str] = mapped_column(
        String,
        default="working",
        nullable=False,
        index=True,
    )  # session|working|long_term
    last_accessed_at: Mapped[str | None] = mapped_column(String, nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[str | None] = mapped_column(String, nullable=True)
    promoted_from: Mapped[str | None] = mapped_column(String, nullable=True)
    last_dream_at: Mapped[str | None] = mapped_column(String, nullable=True)

    def evidence_ids_list(self) -> list[str]:
        """解析 evidence_ids JSON 数组"""
        try:
            result = json.loads(self.evidence_ids) if self.evidence_ids else []
            return result if isinstance(result, list) else []
        except json.JSONDecodeError:
            return []

    def metadata_dict(self) -> dict[str, Any]:
        """解析 metadata_json"""
        return _parse_json_dict(self.metadata_json)


class ConflictAuditORM(Base):
    __tablename__ = "conflict_audit"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    entity_key: Mapped[str] = mapped_column(String, index=True, nullable=False)
    old_claim_id: Mapped[str | None] = mapped_column(String, nullable=True)
    new_claim_id: Mapped[str] = mapped_column(String, nullable=False)
    # REINFORCE/UPDATE/ANNOTATE/FLAG/REJECT
    resolution: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ClaimRelationORM(Base):
    __tablename__ = "claim_relations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    source_claim_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    target_claim_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    # IMPLIES|CONTRADICTS|RELATED_TO
    relation_type: Mapped[str] = mapped_column(
        String,
        index=True,
        nullable=False,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    evidence_ids: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    # llm|rule|user|system
    inferred_by: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="system",
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class SessionMemoryORM(Base):
    """会话记忆表 - 临时短期记忆存储

    参考：plan-multi-level-memory.md
    """

    __tablename__ = "session_memories"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    session_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # context|state|reference
    memory_type: Mapped[str] = mapped_column(
        String,
        default="context",
        nullable=False,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    expires_at: Mapped[str | None] = mapped_column(String, nullable=True)  # 默认 +2 hours
    state: Mapped[str] = mapped_column(String, default="active", nullable=False)  # active|expired


class MemoryLevelTransitionORM(Base):
    """记忆层级流转日志 - 审计追踪

    参考：plan-multi-level-memory.md
    """

    __tablename__ = "memory_level_transitions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    claim_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    from_level: Mapped[str] = mapped_column(String, nullable=False)  # session|working|long_term
    to_level: Mapped[str] = mapped_column(String, nullable=False)  # session|working|long_term
    # auto_promote|auto_demote|user_action|system
    reason: Mapped[str] = mapped_column(String, nullable=False)
    triggered_by: Mapped[str | None] = mapped_column(String, nullable=True)  # 用户ID或 system
    decision_basis_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    def decision_basis_dict(self) -> dict[str, Any] | None:
        return _parse_json_dict_or_none(self.decision_basis_json)


class MemoryAccessLogORM(Base):
    """记忆访问日志 - 每次 recall 记录访问事件

    参考：plan-2026-05-04-memory-hardening-access-audit.md
    """

    __tablename__ = "memory_access_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    claim_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    access_type: Mapped[str] = mapped_column(String, nullable=False)  # recall|inspect|maintenance
    track_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, index=True)


class UserORM(Base):
    __tablename__ = "user"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    default_person_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class PersonORM(Base):
    __tablename__ = "person"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class PlatformIdentityORM(Base):
    __tablename__ = "platform_identity"
    __table_args__ = (
        UniqueConstraint("platform", "platform_user_id", name="uq_platform_identity"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String, nullable=False)
    platform_user_id: Mapped[str] = mapped_column(String, nullable=False)
    is_self: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class PersonAliasORM(Base):
    __tablename__ = "person_alias"

    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), primary_key=True)
    alias: Mapped[str] = mapped_column(String, primary_key=True)


class OperationLogORM(Base):
    """操作审计日志 - 记录每次写命令调用"""

    __tablename__ = "operation_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    timestamp: Mapped[str] = mapped_column(String, nullable=False, index=True)
    command_group: Mapped[str] = mapped_column(String, nullable=False, index=True)
    command_name: Mapped[str] = mapped_column(String, nullable=False)
    params_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, index=True)  # success|error
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    rows_affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False, default="cli")  # cli|mcp
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class SopExecutionLogORM(Base):
    """SOP 执行记录 - 追踪每次 SOP 执行的状态与结果"""

    __tablename__ = "sop_execution_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    sop_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    run_at: Mapped[str] = mapped_column(String, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False, index=True)  # success|failure
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    steps_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    steps_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ConversationORM(Base):
    __tablename__ = "conversation"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    person_key: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    memory_mode: Mapped[str] = mapped_column(
        String, nullable=False, default="manual"
    )  # manual / auto / batch
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False, index=True)


class MessageORM(Base):
    __tablename__ = "message"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String, ForeignKey("conversation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String, nullable=False)  # user / assistant / system / tool
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    tool_call_id: Mapped[str | None] = mapped_column(String, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    files_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[str] = mapped_column(String, nullable=False, index=True)

    def tool_calls_list(self) -> list[dict[str, Any]]:
        try:
            result = json.loads(self.tool_calls) if self.tool_calls else []
            return result if isinstance(result, list) else []
        except json.JSONDecodeError:
            return []

    def metadata_dict(self) -> dict[str, Any]:
        return _parse_json_dict(self.metadata_json)
