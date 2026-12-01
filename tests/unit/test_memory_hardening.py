"""Tests for memory hardening: access audit, transitions --days."""

from __future__ import annotations

from typer.testing import CliRunner

from openeternal.cli.commands.memory import memory_app
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.models import Base, MemoryAccessLogORM

runner = CliRunner()


def _make_tmp_db(tmp_path):
    db_path = tmp_path / "test.db"
    db_path.touch()
    return str(db_path)


def _seed_claim(db_path: str, claim_id: str = "c1", memory_level: str = "session") -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    store = ClaimStore(session)
    from openeternal.core.memory.model import Claim

    claim = Claim(
        id=claim_id,
        claim_type="fact",
        entity_key="person::test",
        content="test claim",
        confidence=0.9,
        evidence_ids=["e1"],
        state="active",
        memory_level=memory_level,
    )
    store.insert(claim)
    session.commit()
    session.close()


class TestAccessLogMigration:
    def test_access_log_table_created(self, tmp_path):
        from sqlalchemy import create_engine, inspect

        db_path = _make_tmp_db(tmp_path)
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        from openeternal.infrastructure.db.migrations import apply_migrations

        apply_migrations(engine)
        insp = inspect(engine)
        assert "memory_access_log" in insp.get_table_names()

    def test_access_log_migration_idempotent(self, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy import text as sa_text

        db_path = _make_tmp_db(tmp_path)
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        from openeternal.infrastructure.db.migrations import apply_migrations

        apply_migrations(engine)
        apply_migrations(engine)  # should not raise
        with engine.begin() as conn:
            result = conn.execute(sa_text("SELECT COUNT(*) FROM memory_access_log"))
            assert result.scalar_one() == 0


class TestRecordAccess:
    def test_record_access_creates_row(self, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        db_path = _make_tmp_db(tmp_path)
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        store.record_access("c1", access_type="recall", now_iso="2026-05-04T00:00:00Z")

        rows = session.query(MemoryAccessLogORM).all()
        assert len(rows) == 1
        assert rows[0].claim_id == "c1"
        assert rows[0].access_type == "recall"
        assert rows[0].track_access is True
        session.close()


class TestUpdateAccessStatsAudit:
    def test_update_access_stats_logs_access(self, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        db_path = _make_tmp_db(tmp_path)
        _seed_claim(db_path, "c1")
        engine = create_engine(f"sqlite:///{db_path}")
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        result = store.update_access_stats("c1", accessed_at="2026-05-04T01:00:00Z")
        assert result is True

        log_rows = session.query(MemoryAccessLogORM).all()
        assert len(log_rows) == 1
        assert log_rows[0].claim_id == "c1"
        assert log_rows[0].access_type == "recall"
        session.close()

    def test_update_access_stats_no_log_on_missing_claim(self, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        db_path = _make_tmp_db(tmp_path)
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        result = store.update_access_stats("nonexistent", accessed_at="2026-05-04T01:00:00Z")
        assert result is False

        log_rows = session.query(MemoryAccessLogORM).all()
        assert len(log_rows) == 0
        session.close()


class TestTransitionsDaysFilter:
    def test_transitions_help_shows_days(self):
        result = runner.invoke(memory_app, ["transitions", "--help"])
        assert result.exit_code == 0
        assert "--days" in result.output


class TestGetTransitionLog:
    def test_get_transition_log_empty(self, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        db_path = _make_tmp_db(tmp_path)
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()

        store = ClaimStore(session)
        result = store.get_transition_log()
        assert result == []
        session.close()
