"""Tests for infrastructure.db.session — SQLite engine/session creation and PRAGMA setup."""

from __future__ import annotations

import threading
from pathlib import Path
from queue import Queue

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.session import (
    create_session_factory,
    create_sqlite_engine,
    migrate_database,
)


class TestCreateSqliteEngine:
    """create_sqlite_engine() PRAGMA configuration tests."""

    def test_foreign_keys_enabled(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            result = conn.execute(text("PRAGMA foreign_keys")).fetchone()
            assert result is not None
            assert int(result[0]) == 1
        engine.dispose()

    def test_journal_mode_wal(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            result = conn.execute(text("PRAGMA journal_mode")).fetchone()
            assert result is not None
            assert result[0].lower() == "wal"
        engine.dispose()

    def test_busy_timeout_set(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            result = conn.execute(text("PRAGMA busy_timeout")).fetchone()
            assert result is not None
            assert int(result[0]) == 5000
        engine.dispose()

    def test_synchronous_normal(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            result = conn.execute(text("PRAGMA synchronous")).fetchone()
            assert result is not None
            # NORMAL = 1
            assert int(result[0]) == 1
        engine.dispose()

    def test_readonly_query_only(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        # Create the DB first (writable)
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE _test (id INTEGER)"))
            conn.commit()
        engine.dispose()

        # Now open readonly
        readonly_engine = create_sqlite_engine(db_path, readonly=True)
        with readonly_engine.connect() as conn:
            result = conn.execute(text("PRAGMA query_only")).fetchone()
            assert result is not None
            assert int(result[0]) == 1
        readonly_engine.dispose()

    def test_readonly_rejects_write(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE _test (id INTEGER)"))
            conn.commit()
        engine.dispose()

        readonly_engine = create_sqlite_engine(db_path, readonly=True)
        with pytest.raises(Exception, match="readonly|query_only"), readonly_engine.connect() as conn:
            conn.execute(text("INSERT INTO _test VALUES (1)"))
            conn.commit()
        readonly_engine.dispose()


class TestCreateSessionFactory:
    """create_session_factory() tests."""

    def test_factory_creates_session(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        factory = create_session_factory(engine)
        session = factory()
        assert isinstance(session, Session)
        session.close()
        engine.dispose()

    def test_session_autoflush_disabled(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        factory = create_session_factory(engine)
        session = factory()
        assert session.autoflush is False
        session.close()
        engine.dispose()

    def test_session_can_close_on_different_thread_after_query(self, tmp_path: Path) -> None:
        """FastAPI sync dependencies may enter and exit context on different threads."""
        db_path = str(tmp_path / "cross-thread.db")
        seed_engine = create_sqlite_engine(db_path)
        migrate_database(seed_engine)
        seed_engine.dispose()
        engine = create_sqlite_engine(db_path, readonly=True)
        try:
            factory = create_session_factory(engine)
            sessions: Queue[Session] = Queue()
            errors: Queue[BaseException] = Queue()
            ready = threading.Barrier(2)

            def open_and_query() -> None:
                session = factory()
                try:
                    assert session.execute(text("SELECT 1")).scalar_one() == 1
                    sessions.put(session)
                    ready.wait(timeout=2)
                except BaseException as exc:  # pragma: no cover - failure path assertion below
                    errors.put(exc)

            def close_session() -> None:
                session = sessions.get(timeout=2)
                ready.wait(timeout=2)
                try:
                    session.close()
                except BaseException as exc:  # pragma: no cover - failure path assertion below
                    errors.put(exc)

            opener = threading.Thread(target=open_and_query)
            closer = threading.Thread(target=close_session)
            opener.start()
            closer.start()
            opener.join(timeout=2)
            closer.join(timeout=2)

            assert not opener.is_alive()
            assert not closer.is_alive()
            assert errors.empty(), list(errors.queue)
        finally:
            engine.dispose()


class TestMigrateDatabase:
    """migrate_database() tests."""

    def test_migrate_creates_schema_version_table(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        results = migrate_database(engine)
        assert isinstance(results, list)
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'")
            ).fetchone()
            assert result is not None
        engine.dispose()

    def test_migrate_is_idempotent(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        engine = create_sqlite_engine(db_path)
        migrate_database(engine)
        results2 = migrate_database(engine)
        # Second run should apply 0 migrations
        assert len(results2) == 0 or all(r.get("applied", 0) == 0 for r in results2)
        engine.dispose()
