from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from openeternal.infrastructure.db._sql_utils import (
    validate_sql_identifier as _validate_sql_identifier,
)
from openeternal.utils.time import utc_now_iso


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Connection], None]
    auto_apply: bool = True
    explicit_key: str | None = None


CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY = "claim_relations_unique"


def _table_columns(conn: Connection, table_name: str) -> set[str]:
    _validate_sql_identifier(table_name, label="table_name")
    result = conn.execute(text(f"PRAGMA table_info({table_name})"))
    return {row[1] for row in result.fetchall()}


def _table_exists(conn: Connection, table_name: str) -> bool:
    row = conn.execute(
        text("SELECT 1 FROM sqlite_master WHERE type='table' AND name = :table_name"),
        {"table_name": table_name},
    ).fetchone()
    return row is not None


def _add_column_if_missing(
    conn: Connection,
    table_name: str,
    column_name: str,
    definition: str,
) -> None:
    _validate_sql_identifier(table_name, label="table_name")
    _validate_sql_identifier(column_name, label="column_name")
    if column_name in _table_columns(conn, table_name):
        return
    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"))


def _ensure_schema_version_table(conn: Connection) -> None:
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
              version INTEGER NOT NULL,
              applied_at TEXT NOT NULL
            )
            """
        )
    )
    existing = conn.execute(text("SELECT COUNT(*) FROM schema_version")).scalar_one()
    if int(existing) == 0:
        conn.execute(
            text("INSERT INTO schema_version(version, applied_at) VALUES (:version, :applied_at)"),
            {"version": 0, "applied_at": utc_now_iso()},
        )


def _set_schema_version(conn: Connection, version: int) -> None:
    conn.execute(
        text("UPDATE schema_version SET version = :version, applied_at = :applied_at"),
        {"version": version, "applied_at": utc_now_iso()},
    )


def _get_current_schema_version(conn: Connection) -> int:
    _ensure_schema_version_table(conn)
    value = conn.execute(text("SELECT version FROM schema_version LIMIT 1")).scalar_one()
    return int(value)


# ---------------------------------------------------------------------------
# Migration 1: Baseline (squashed from old migrations 1-3, 5-10)
#
# Creates all tables in their final schema for fresh databases.
# For existing databases (version >= 1), this migration is skipped.
# ---------------------------------------------------------------------------


def _migration_0001_baseline(conn: Connection) -> None:
    # --- Identity tables (old migration 1) ---
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS person (
              id TEXT PRIMARY KEY,
              display_name TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS user (
              id TEXT PRIMARY KEY,
              default_person_id TEXT NULL REFERENCES person(id),
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS platform_identity (
              id TEXT PRIMARY KEY,
              person_id TEXT NOT NULL REFERENCES person(id),
              platform TEXT NOT NULL,
              platform_user_id TEXT NOT NULL,
              is_self INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_platform_identity
            ON platform_identity(platform, platform_user_id)
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS idx_platform_identity_person_id
            ON platform_identity(person_id)
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS person_alias (
              person_id TEXT NOT NULL REFERENCES person(id),
              alias TEXT NOT NULL,
              PRIMARY KEY(person_id, alias)
            )
            """
        )
    )

    # --- Core tables (old migrations 1-3, 5) ---
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS evidence (
              id TEXT PRIMARY KEY,
              content TEXT NOT NULL,
              source TEXT NOT NULL UNIQUE,
              captured_at TEXT NOT NULL,
              ingested_at TEXT NULL,
              type TEXT NOT NULL,
              metadata_json TEXT NOT NULL,
              is_deleted INTEGER NOT NULL DEFAULT 0,
              deleted_at TEXT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_evidence_captured_at ON evidence(captured_at)")
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_evidence_source ON evidence(source)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_evidence_type ON evidence(type)"))

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS claim (
              id TEXT PRIMARY KEY,
              claim_type TEXT NOT NULL,
              entity_key TEXT NOT NULL,
              content TEXT NOT NULL,
              confidence FLOAT NOT NULL,
              evidence_ids TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'active',
              created_at TEXT NOT NULL,
              superseded_by TEXT NULL,
              metadata_json TEXT NULL,
              memory_level TEXT NOT NULL DEFAULT 'working',
              last_accessed_at TEXT NULL,
              access_count INTEGER NOT NULL DEFAULT 0,
              expires_at TEXT NULL,
              promoted_from TEXT NULL,
              last_dream_at TEXT NULL
            )
            """
        )
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_claim_claim_type ON claim(claim_type)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_claim_entity_key ON claim(entity_key)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_claim_state ON claim(state)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_claim_memory_level ON claim(memory_level)"))

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS conflict_audit (
              id TEXT PRIMARY KEY,
              entity_key TEXT NOT NULL,
              old_claim_id TEXT NULL,
              new_claim_id TEXT NOT NULL,
              resolution TEXT NOT NULL,
              reason TEXT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_conflict_audit_entity_key ON conflict_audit(entity_key)"
        )
    )

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS claim_relations (
              id TEXT PRIMARY KEY,
              source_claim_id TEXT NOT NULL,
              target_claim_id TEXT NOT NULL,
              relation_type TEXT NOT NULL,
              confidence FLOAT NOT NULL DEFAULT 0.5,
              evidence_ids TEXT NULL,
              inferred_by TEXT NOT NULL DEFAULT 'system',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_claim_relations_source"
            " ON claim_relations(source_claim_id)"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_claim_relations_target"
            " ON claim_relations(target_claim_id)"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_claim_relations_type ON claim_relations(relation_type)"
        )
    )

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS session_memories (
              id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL,
              user_id TEXT NOT NULL,
              content TEXT NOT NULL,
              memory_type TEXT NOT NULL DEFAULT 'context',
              created_at TEXT NOT NULL,
              expires_at TEXT NULL,
              state TEXT NOT NULL DEFAULT 'active'
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_session_memories_session_id"
            " ON session_memories(session_id)"
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_session_memories_user_id ON session_memories(user_id)")
    )

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS memory_level_transitions (
              id TEXT PRIMARY KEY,
              claim_id TEXT NOT NULL,
              from_level TEXT NOT NULL,
              to_level TEXT NOT NULL,
              reason TEXT NOT NULL,
              triggered_by TEXT NULL,
              decision_basis_json TEXT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_memory_level_transitions_claim_id"
            " ON memory_level_transitions(claim_id)"
        )
    )

    # --- Logging tables (old migrations 6-7) ---
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS memory_access_log (
              id TEXT PRIMARY KEY,
              claim_id TEXT NOT NULL,
              access_type TEXT NOT NULL,
              track_access INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_memory_access_log_claim_id"
            " ON memory_access_log(claim_id)"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_memory_access_log_created_at"
            " ON memory_access_log(created_at)"
        )
    )

    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS operation_log (
              id TEXT PRIMARY KEY,
              timestamp TEXT NOT NULL,
              command_group TEXT NOT NULL,
              command_name TEXT NOT NULL,
              params_json TEXT NULL,
              duration_ms INTEGER NOT NULL,
              status TEXT NOT NULL,
              error_message TEXT NULL,
              rows_affected INTEGER NULL,
              source TEXT NOT NULL DEFAULT 'cli',
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_operation_log_timestamp ON operation_log(timestamp)")
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_operation_log_command"
            " ON operation_log(command_group, command_name)"
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_operation_log_status ON operation_log(status)")
    )

    # --- Conversation tables (old migration 9) ---
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS conversation (
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              person_key TEXT NULL,
              memory_mode TEXT NOT NULL DEFAULT 'manual',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_conversation_person_key ON conversation(person_key)")
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_conversation_updated_at ON conversation(updated_at)")
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS message (
              id TEXT PRIMARY KEY,
              conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
              role TEXT NOT NULL,
              content TEXT NOT NULL,
              tool_calls TEXT NULL,
              tool_call_id TEXT NULL,
              metadata_json TEXT NOT NULL DEFAULT '{}',
              files_json TEXT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_message_conversation_id ON message(conversation_id)")
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_message_created_at ON message(created_at)"))

    # --- SOP execution log (from schema.sql, not in old migrations) ---
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS sop_execution_log (
              id TEXT PRIMARY KEY,
              sop_id TEXT NOT NULL,
              run_at TEXT NOT NULL,
              status TEXT NOT NULL,
              duration_s REAL NOT NULL,
              evidence_count INTEGER NOT NULL DEFAULT 0,
              error_message TEXT NULL,
              steps_completed INTEGER NOT NULL DEFAULT 0,
              steps_total INTEGER NOT NULL DEFAULT 0
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_sop_execution_log_sop_id ON sop_execution_log(sop_id)")
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_sop_execution_log_run_at ON sop_execution_log(run_at)")
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_sop_execution_log_status ON sop_execution_log(status)")
    )


# ---------------------------------------------------------------------------
# Migration 4: Claim relations UNIQUE + FK (explicit-only, destructive rebuild)
# ---------------------------------------------------------------------------


def _migration_0004_claim_relations_unique_fk(conn: Connection) -> None:
    if not _table_exists(conn, "claim"):
        raise RuntimeError("claim table must exist before claim_relations unique/FK migration")
    if not _table_exists(conn, "claim_relations"):
        raise RuntimeError(
            "claim_relations table must exist before claim_relations unique/FK migration"
        )

    conn.execute(text("DROP TABLE IF EXISTS claim_relations__explicit_new"))
    conn.execute(
        text(
            """
            CREATE TABLE claim_relations__explicit_new (
              id TEXT PRIMARY KEY,
              source_claim_id TEXT NOT NULL REFERENCES claim(id),
              target_claim_id TEXT NOT NULL REFERENCES claim(id),
              relation_type TEXT NOT NULL,
              confidence FLOAT NOT NULL DEFAULT 0.5,
              evidence_ids TEXT NULL,
              inferred_by TEXT NOT NULL DEFAULT 'system',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            """
            INSERT INTO claim_relations__explicit_new (
              id,
              source_claim_id,
              target_claim_id,
              relation_type,
              confidence,
              evidence_ids,
              inferred_by,
              created_at,
              updated_at
            )
            SELECT
              id,
              source_claim_id,
              target_claim_id,
              relation_type,
              confidence,
              evidence_ids,
              inferred_by,
              created_at,
              updated_at
            FROM claim_relations
            """
        )
    )
    conn.execute(text("DROP TABLE claim_relations"))
    conn.execute(text("ALTER TABLE claim_relations__explicit_new RENAME TO claim_relations"))
    conn.execute(
        text(
            """
            CREATE UNIQUE INDEX uq_claim_relations_directed_edge
            ON claim_relations(source_claim_id, target_claim_id, relation_type)
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE INDEX idx_claim_relations_source
            ON claim_relations(source_claim_id)
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE INDEX idx_claim_relations_target
            ON claim_relations(target_claim_id)
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE INDEX idx_claim_relations_type
            ON claim_relations(relation_type)
            """
        )
    )


# ---------------------------------------------------------------------------
# Migration 11: Dream column (last_dream_at on claim)
#
# DEPRECATED: This migration is a no-op for fresh databases.
# The baseline (migration 1) already includes the last_dream_at column.
# Kept for backward compatibility with databases at version 4-10.
# ---------------------------------------------------------------------------


def _migration_0011_dream_column(conn: Connection) -> None:
    """Add last_dream_at column to claim table for dream mode tracking."""
    _add_column_if_missing(conn, "claim", "last_dream_at", "TEXT NULL")


# ---------------------------------------------------------------------------
# Migration 12: Bridge (creates missing tables for existing DBs at v3-v10)
#
# DEPRECATED: This migration is a legacy bridge for databases at versions 3-10.
# For fresh databases, this is a complete no-op.
# Can be removed when no databases at versions 3-10 remain.
# ---------------------------------------------------------------------------


def _migration_0012_bridge(conn: Connection) -> None:
    # session_memories state column (old migration 5)
    if _table_exists(conn, "session_memories"):
        _add_column_if_missing(
            conn,
            "session_memories",
            "state",
            "TEXT NOT NULL DEFAULT 'active'",
        )

    # memory_access_log (old migration 6)
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS memory_access_log (
              id TEXT PRIMARY KEY,
              claim_id TEXT NOT NULL,
              access_type TEXT NOT NULL,
              track_access INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_memory_access_log_claim_id"
            " ON memory_access_log(claim_id)"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_memory_access_log_created_at"
            " ON memory_access_log(created_at)"
        )
    )

    # operation_log (old migration 7)
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS operation_log (
              id TEXT PRIMARY KEY,
              timestamp TEXT NOT NULL,
              command_group TEXT NOT NULL,
              command_name TEXT NOT NULL,
              params_json TEXT NULL,
              duration_ms INTEGER NOT NULL,
              status TEXT NOT NULL,
              error_message TEXT NULL,
              rows_affected INTEGER NULL,
              source TEXT NOT NULL DEFAULT 'cli',
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_operation_log_timestamp ON operation_log(timestamp)")
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_operation_log_command"
            " ON operation_log(command_group, command_name)"
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_operation_log_status ON operation_log(status)")
    )

    # conversation + message (old migration 9)
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS conversation (
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              person_key TEXT NULL,
              memory_mode TEXT NOT NULL DEFAULT 'manual',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_conversation_person_key ON conversation(person_key)")
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_conversation_updated_at ON conversation(updated_at)")
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS message (
              id TEXT PRIMARY KEY,
              conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
              role TEXT NOT NULL,
              content TEXT NOT NULL,
              tool_calls TEXT NULL,
              tool_call_id TEXT NULL,
              metadata_json TEXT NOT NULL DEFAULT '{}',
              files_json TEXT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS idx_message_conversation_id ON message(conversation_id)")
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_message_created_at ON message(created_at)"))

    # FTS tables + triggers (old migrations 8, 10)
    if _table_exists(conn, "evidence"):
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts
                USING fts5(content, content=evidence, content_rowid=rowid, tokenize=unicode61)
                """
            )
        )
        conn.execute(text("INSERT INTO evidence_fts(evidence_fts) VALUES('rebuild')"))
        for trigger_sql in [
            (
                "CREATE TRIGGER IF NOT EXISTS evidence_fts_ai AFTER INSERT ON evidence "
                "WHEN NEW.is_deleted = 0 "
                "BEGIN "
                "  INSERT INTO evidence_fts(rowid, content) VALUES (NEW.rowid, NEW.content); "
                "END"
            ),
            (
                "CREATE TRIGGER IF NOT EXISTS evidence_fts_ad AFTER DELETE ON evidence "
                "BEGIN "
                "  INSERT INTO evidence_fts(evidence_fts, rowid, content) "
                "  VALUES('delete', OLD.rowid, OLD.content); "
                "END"
            ),
            (
                "CREATE TRIGGER IF NOT EXISTS evidence_fts_au "
                "AFTER UPDATE OF content, is_deleted ON evidence "
                "BEGIN "
                "  INSERT INTO evidence_fts(evidence_fts, rowid, content) "
                "  VALUES('delete', OLD.rowid, OLD.content); "
                "  INSERT INTO evidence_fts(rowid, content) "
                "  SELECT NEW.rowid, NEW.content WHERE NEW.is_deleted = 0; "
                "END"
            ),
        ]:
            conn.execute(text(trigger_sql))

    if _table_exists(conn, "claim"):
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS claims_fts
                USING fts5(content, entity_key, content=claim,
                          content_rowid=rowid, tokenize=unicode61)
                """
            )
        )
        conn.execute(text("INSERT INTO claims_fts(claims_fts) VALUES('rebuild')"))
        for trigger_sql in [
            (
                "CREATE TRIGGER IF NOT EXISTS claims_fts_ai AFTER INSERT ON claim "
                "WHEN NEW.state = 'active' "
                "BEGIN "
                "  INSERT INTO claims_fts(rowid, content, entity_key) "
                "  VALUES (NEW.rowid, NEW.content, NEW.entity_key); "
                "END"
            ),
            (
                "CREATE TRIGGER IF NOT EXISTS claims_fts_ad AFTER DELETE ON claim "
                "BEGIN "
                "  INSERT INTO claims_fts(claims_fts, rowid, content, entity_key) "
                "  VALUES('delete', OLD.rowid, OLD.content, OLD.entity_key); "
                "END"
            ),
            (
                "CREATE TRIGGER IF NOT EXISTS claims_fts_au "
                "AFTER UPDATE OF content, entity_key, state ON claim "
                "BEGIN "
                "  INSERT INTO claims_fts(claims_fts, rowid, content, entity_key) "
                "  VALUES('delete', OLD.rowid, OLD.content, OLD.entity_key); "
                "  INSERT INTO claims_fts(rowid, content, entity_key) "
                "  SELECT NEW.rowid, NEW.content, NEW.entity_key WHERE NEW.state = 'active'; "
                "END"
            ),
        ]:
            conn.execute(text(trigger_sql))


# ---------------------------------------------------------------------------
# Migration 13: Add is_pinned column to conversation
#
# NOTE: This migration adds is_pinned which is NOT in the baseline.
# It will be folded into the baseline in the next schema squash.
# ---------------------------------------------------------------------------


def _migration_0013_conversation_is_pinned(conn: Connection) -> None:
    """Add is_pinned boolean column to conversation table."""
    _add_column_if_missing(conn, "conversation", "is_pinned", "INTEGER NOT NULL DEFAULT 0")


# ---------------------------------------------------------------------------
# Migration 14: Add valid_from/valid_to columns to claim table
# ---------------------------------------------------------------------------


def _migration_0014_claim_validity_columns(conn: Connection) -> None:
    """Add valid_from and valid_to columns to claim table."""
    existing = _table_columns(conn, "claim")

    if "valid_from" not in existing:
        conn.execute(text("ALTER TABLE claim ADD COLUMN valid_from TEXT NULL"))
    if "valid_to" not in existing:
        conn.execute(text("ALTER TABLE claim ADD COLUMN valid_to TEXT NULL"))


# ---------------------------------------------------------------------------
# Migration 15: Add files_json column to message table
# ---------------------------------------------------------------------------


def _migration_0015_message_files_json(conn: Connection) -> None:
    """Add files_json column to message table for file attachment persistence."""
    _add_column_if_missing(conn, "message", "files_json", "TEXT NULL")


# ---------------------------------------------------------------------------
# Migration 16: Composite indexes for common query patterns
# ---------------------------------------------------------------------------


def _migration_0016_composite_indexes(conn: Connection) -> None:
    """Add composite indexes for common query patterns."""
    # claim(state, memory_level) — most common filter pattern
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_claim_state_memory_level ON claim(state, memory_level)")
    )
    # claim(entity_key, state) — entity prefix + state filter
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_claim_entity_key_state ON claim(entity_key, state)")
    )
    # conversation(is_pinned, updated_at) — pinned conversations sorted to top
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_conversation_pinned_updated"
            " ON conversation(is_pinned DESC, updated_at DESC)"
        )
    )


# ---------------------------------------------------------------------------
# Migration 17: Performance indexes for high-fanout query patterns
# ---------------------------------------------------------------------------


def _migration_0017_performance_indexes(conn: Connection) -> None:
    """Add composite indexes for common filtered-list query patterns."""
    # evidence(type, captured_at) — filtered listing sorted by capture time
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_evidence_type_captured_at"
            " ON evidence(type, captured_at)"
        )
    )
    # claim(entity_key, created_at) — entity lookups sorted by creation time
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_claim_entity_key_created_at"
            " ON claim(entity_key, created_at)"
        )
    )


# ---------------------------------------------------------------------------
# Migration registry
# ---------------------------------------------------------------------------

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="baseline",
        apply=_migration_0001_baseline,
    ),
    Migration(
        version=4,
        name="claim_relations_unique_fk",
        apply=_migration_0004_claim_relations_unique_fk,
        auto_apply=False,
        explicit_key=CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
    ),
    Migration(
        version=11,
        name="dream_column",
        apply=_migration_0011_dream_column,
    ),
    Migration(
        version=12,
        name="bridge",
        apply=_migration_0012_bridge,
    ),
    Migration(
        version=13,
        name="conversation_is_pinned",
        apply=_migration_0013_conversation_is_pinned,
    ),
    Migration(
        version=14,
        name="claim_validity_columns",
        apply=_migration_0014_claim_validity_columns,
    ),
    Migration(
        version=15,
        name="message_files_json",
        apply=_migration_0015_message_files_json,
    ),
    Migration(
        version=16,
        name="composite_indexes",
        apply=_migration_0016_composite_indexes,
    ),
    Migration(
        version=17,
        name="performance_indexes",
        apply=_migration_0017_performance_indexes,
    ),
)


LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version if MIGRATIONS else 0


def _normalize_explicit_keys(include_explicit: set[str] | None) -> set[str]:
    return {key for key in (include_explicit or set()) if key}


def _should_apply_migration(migration: Migration, *, explicit_keys: set[str]) -> bool:
    if migration.auto_apply:
        return True
    return migration.explicit_key is not None and migration.explicit_key in explicit_keys


def registered_explicit_migration_keys() -> set[str]:
    return {
        migration.explicit_key
        for migration in MIGRATIONS
        if not migration.auto_apply and migration.explicit_key is not None
    }


def explicit_migration_registered(explicit_key: str) -> bool:
    return explicit_key in registered_explicit_migration_keys()


def get_schema_version(engine: Engine) -> int:
    with engine.begin() as conn:
        return _get_current_schema_version(conn)


def inspect_schema_version(db_path: str | Path) -> int | None:
    path = Path(db_path).expanduser().resolve()
    if not path.exists():
        return None

    conn = sqlite3.connect(path)
    try:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ).fetchone()
        if table is None:
            return None
        row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
        if row is None or row[0] is None:
            return None
        return int(row[0])
    finally:
        conn.close()


def apply_migrations(
    engine: Engine,
    *,
    include_explicit: set[str] | None = None,
) -> list[dict[str, int | str]]:
    applied: list[dict[str, int | str]] = []
    explicit_keys = _normalize_explicit_keys(include_explicit)
    with engine.begin() as conn:
        current_version = _get_current_schema_version(conn)
        for migration in MIGRATIONS:
            if migration.version <= current_version:
                continue
            if not _should_apply_migration(migration, explicit_keys=explicit_keys):
                # Do not skip over a pending explicit-only migration; later migrations must
                # wait until the operator explicitly requests this migration class.
                break
            migration.apply(conn)
            _set_schema_version(conn, migration.version)
            payload: dict[str, int | str] = {
                "version": migration.version,
                "name": migration.name,
            }
            if migration.explicit_key is not None:
                payload["explicit_key"] = migration.explicit_key
            applied.append(payload)
    return applied
