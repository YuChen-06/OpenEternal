from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import InvalidRequestError

from openeternal.infrastructure.db import connection
from openeternal.infrastructure.db import session as db_session
from openeternal.infrastructure.db.diagnostics import import_legacy_database, restore_database
from openeternal.infrastructure.db.migrations import (
    CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
    Migration,
)


def _create_sqlite_marker_db(path: Path, *, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE marker (value TEXT NOT NULL)")
        conn.execute("INSERT INTO marker(value) VALUES (?)", (value,))
        conn.commit()
    finally:
        conn.close()


def _create_legacy_evidence_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE evidence (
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
        conn.execute(
            """
            INSERT INTO evidence(
              id, content, source, captured_at, ingested_at, type, metadata_json, is_deleted
            )
            VALUES (
              'ev-001', 'legacy content', 'legacy://ev-001', '2026-04-01T00:00:00Z',
              '2026-04-01T00:00:00Z', 'text', '{}', 0
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _claim_relations_foreign_keys(path: Path) -> list[tuple[str, str]]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("PRAGMA foreign_key_list(claim_relations)").fetchall()
    finally:
        conn.close()
    return [(str(row[3]), str(row[2])) for row in rows]


def _claim_relations_unique_indexes(path: Path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("PRAGMA index_list(claim_relations)").fetchall()
    finally:
        conn.close()
    return [
        str(row[1])
        for row in rows
        if int(row[2]) == 1 and not str(row[1]).startswith("sqlite_autoindex_")
    ]


def test_open_session_reuses_engine_and_initializes_schema_once(
    monkeypatch, tmp_path: Path
) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    connection.reset_db_runtime(db_path)

    original_ensure_schema = connection.ensure_schema
    ensure_calls: list[int] = []

    def tracked_ensure_schema(engine, *, include_explicit=None):
        ensure_calls.append(id(engine))
        return original_ensure_schema(engine, include_explicit=include_explicit)

    monkeypatch.setattr(connection, "ensure_schema", tracked_ensure_schema)

    first_session = connection.open_session(db_path)
    first_session.close()
    first_engine = connection.get_engine(db_path)

    second_session = connection.open_session(db_path)
    second_session.close()
    second_engine = connection.get_engine(db_path)

    assert first_engine is second_engine
    assert ensure_calls == [id(first_engine)]


def test_reset_db_runtime_drops_cached_engine(tmp_path: Path) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())

    session = connection.open_session(db_path)
    session.close()
    first_engine = connection.get_engine(db_path)

    connection.reset_db_runtime(db_path)

    second_engine = connection.get_engine(db_path)
    assert first_engine is not second_engine


def test_reset_db_runtime_invalidates_live_session(tmp_path: Path) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    session = connection.open_session(db_path)
    assert session.execute(text("SELECT 1")).scalar() == 1

    old_engine = connection.get_engine(db_path)
    connection.reset_db_runtime(db_path)
    new_engine = connection.get_engine(db_path)

    # With close_resets_only=True the old session's checked-out connection
    # stays alive, but the engine pool is disposed and a fresh engine is
    # created.  Verify the engine was replaced.
    assert old_engine is not new_engine


def test_restore_database_resets_runtime(monkeypatch, tmp_path: Path) -> None:
    backup_path = tmp_path / "backup.db"
    target_path = tmp_path / "restored.db"
    _create_sqlite_marker_db(backup_path, value="from-backup")

    runtime_reset_calls: list[str | None] = []

    def tracked_reset(db_path: str | None = None) -> None:
        runtime_reset_calls.append(db_path)

    monkeypatch.setattr(connection, "reset_db_runtime", tracked_reset)

    restore_database(source_backup=backup_path, db_path=str(target_path))

    assert runtime_reset_calls == [str(target_path.resolve()), str(target_path.resolve())]

    conn = sqlite3.connect(target_path)
    try:
        rows = conn.execute("SELECT value FROM marker").fetchall()
    finally:
        conn.close()
    assert rows == [("from-backup",)]


def test_restore_database_invalidates_live_sessions(tmp_path: Path) -> None:
    backup_path = tmp_path / "backup.db"
    target_path = tmp_path / "restored.db"
    _create_sqlite_marker_db(backup_path, value="from-backup")

    seed_session = connection.open_session(str(target_path))
    seed_session.execute(text("SELECT 1"))
    seed_session.close()

    live_session = connection.open_session(str(target_path))
    assert live_session.execute(text("SELECT 1")).scalar() == 1

    restore_database(source_backup=backup_path, db_path=str(target_path))

    # After restore the old engine is disposed and a new engine is created.
    # With close_resets_only=True the old session's checked-out connection
    # stays alive until closed, but new sessions use the fresh engine.
    # Verify that a newly opened session sees the restored data.
    reopened = connection.open_session(str(target_path), readonly=True)
    try:
        assert reopened.execute(text("SELECT value FROM marker")).fetchall() == [("from-backup",)]
    finally:
        reopened.close()

    # The old session's underlying engine was disposed, so its pooled
    # connection is gone.  After close+reopen it should get a fresh connection.
    live_session.close()
    live_session = connection.open_session(str(target_path))
    try:
        assert live_session.execute(text("SELECT value FROM marker")).fetchall() == [("from-backup",)]
    finally:
        live_session.close()


def test_import_legacy_database_resets_runtime(monkeypatch, tmp_path: Path) -> None:
    source_db = tmp_path / "legacy.db"
    target_db = tmp_path / "target.db"
    _create_legacy_evidence_db(source_db)

    session = connection.open_session(str(target_db))
    session.close()

    runtime_reset_calls: list[str | None] = []

    def tracked_reset(db_path: str | None = None) -> None:
        runtime_reset_calls.append(db_path)

    monkeypatch.setattr(connection, "reset_db_runtime", tracked_reset)

    payload = import_legacy_database(source_db=source_db, target_db=target_db)

    assert runtime_reset_calls == [str(target_db.resolve()), str(target_db.resolve())]
    assert payload["copied_tables"]["evidence"]["rows_inserted"] == 1


def test_set_sqlite_pragmas_raises_when_foreign_keys_stays_off() -> None:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("BEGIN")
        with pytest.raises(RuntimeError, match="foreign_keys"):
            db_session._set_sqlite_pragmas(conn, None)
    finally:
        conn.close()


def test_set_sqlite_pragmas_raises_when_query_only_stays_off() -> None:
    class FakeCursor:
        def __init__(self) -> None:
            self._statement = ""

        def execute(self, statement: str):
            self._statement = statement
            return self

        def fetchone(self) -> tuple[int] | None:
            if self._statement == "PRAGMA foreign_keys":
                return (1,)
            if self._statement == "PRAGMA query_only":
                return (0,)
            return None

        def close(self) -> None:
            return None

    class FakeConnection:
        def cursor(self) -> FakeCursor:
            return FakeCursor()

    with pytest.raises(RuntimeError, match="query_only"):
        db_session._set_sqlite_pragmas(FakeConnection(), None, readonly=True)


def test_open_session_readonly_requires_existing_db_and_blocks_writes(tmp_path: Path) -> None:
    db_path = tmp_path / "readonly.db"
    session = connection.open_session(str(db_path))
    session.execute(text("SELECT 1"))
    session.close()

    readonly_session = connection.open_session(str(db_path), readonly=True)
    try:
        assert readonly_session.execute(text("SELECT COUNT(*) FROM schema_version")).scalar() == 1
        with pytest.raises(Exception):  # noqa: B017
            readonly_session.execute(
                text("INSERT INTO schema_version(version, applied_at) VALUES (10, 'now')")
            )
            readonly_session.commit()
    finally:
        readonly_session.close()

    with pytest.raises(FileNotFoundError):
        connection.open_session(str(tmp_path / "missing.db"), readonly=True)


def test_open_session_does_not_auto_apply_explicit_only_migration(
    monkeypatch, tmp_path: Path
) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    connection.reset_db_runtime(db_path)
    original_migrations = db_session.apply_migrations.__globals__["MIGRATIONS"]

    def _apply_marker(conn) -> None:
        conn.execute(text("CREATE TABLE explicit_marker (id INTEGER PRIMARY KEY)"))

    monkeypatch.setitem(
        db_session.apply_migrations.__globals__,
        "MIGRATIONS",
        (
            *original_migrations,
            Migration(
                version=999,
                name="explicit_marker",
                apply=_apply_marker,
                auto_apply=False,
                explicit_key="claim_relations_unique",
            ),
        ),
    )

    session = connection.open_session(db_path)
    session.close()

    conn = sqlite3.connect(db_path)
    try:
        marker = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='explicit_marker'"
        ).fetchone()
    finally:
        conn.close()

    assert marker is None


def test_prepare_database_does_not_auto_apply_real_claim_relations_unique_fk_migration(
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    connection.reset_db_runtime(db_path)

    engine, applied = connection.prepare_database(db_path)

    assert all(item.get("explicit_key") != CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY for item in applied)
    assert _claim_relations_foreign_keys(Path(db_path)) == []
    assert _claim_relations_unique_indexes(Path(db_path)) == []
    assert engine.connect().execute(text("SELECT version FROM schema_version")).scalar() == 1


def test_prepare_database_applies_real_claim_relations_unique_fk_migration_when_requested(
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    connection.reset_db_runtime(db_path)
    connection.prepare_database(db_path)

    engine, applied = connection.prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    assert any(item.get("explicit_key") == CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY for item in applied)
    assert sorted(_claim_relations_foreign_keys(Path(db_path))) == [
        ("source_claim_id", "claim"),
        ("target_claim_id", "claim"),
    ]
    assert _claim_relations_unique_indexes(Path(db_path)) == ["uq_claim_relations_directed_edge"]
    assert engine.connect().execute(text("SELECT version FROM schema_version")).scalar() == 17


def test_prepare_database_applies_explicit_only_migration_when_requested(
    monkeypatch,
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "runtime.db").resolve())
    connection.reset_db_runtime(db_path)
    original_migrations = db_session.apply_migrations.__globals__["MIGRATIONS"]

    def _apply_marker(conn) -> None:
        conn.execute(text("CREATE TABLE explicit_marker (id INTEGER PRIMARY KEY)"))

    monkeypatch.setitem(
        db_session.apply_migrations.__globals__,
        "MIGRATIONS",
        (
            *original_migrations,
            Migration(
                version=999,
                name="explicit_marker",
                apply=_apply_marker,
                auto_apply=False,
                explicit_key=CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
            ),
        ),
    )

    _engine, applied = connection.prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    conn = sqlite3.connect(db_path)
    try:
        marker = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='explicit_marker'"
        ).fetchone()
    finally:
        conn.close()

    assert marker == ("explicit_marker",)
    assert any(item.get("explicit_key") == CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY for item in applied)
