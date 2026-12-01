"""Tests for infrastructure.db.sop_store — SOP execution log CRUD."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.models import Base
from openeternal.infrastructure.db.sop_store import SopStore


@pytest.fixture()
def db_session(tmp_path: Path):
    """Create an in-memory SQLite session with all tables."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    yield session
    session.close()
    engine.dispose()


class TestRecordExecution:
    """record_execution() tests."""

    def test_creates_log_entry(self, db_session: Session) -> None:
        store = SopStore(db_session)
        log = store.record_execution(
            "sop-1", status="success", duration_s=2.5,
            steps_completed=3, steps_total=3,
        )
        assert log.id
        assert log.sop_id == "sop-1"
        assert log.status == "success"
        assert log.duration_s == 2.5
        assert log.steps_completed == 3
        assert log.steps_total == 3
        assert log.evidence_count == 0

    def test_optional_fields(self, db_session: Session) -> None:
        store = SopStore(db_session)
        log = store.record_execution(
            "sop-2", status="failure", duration_s=1.0,
            steps_completed=1, steps_total=5,
            evidence_count=10, error_message="timeout",
            run_at="2026-01-01T00:00:00Z",
        )
        assert log.evidence_count == 10
        assert log.error_message == "timeout"
        assert log.run_at == "2026-01-01T00:00:00Z"


class TestListExecutions:
    """list_executions() tests."""

    def test_returns_all_executions(self, db_session: Session) -> None:
        store = SopStore(db_session)
        store.record_execution("sop-1", status="success", duration_s=1.0, steps_completed=1, steps_total=1)
        store.record_execution("sop-1", status="failure", duration_s=2.0, steps_completed=0, steps_total=1)
        store.record_execution("sop-2", status="success", duration_s=3.0, steps_completed=1, steps_total=1)

        results = store.list_executions()
        assert len(results) == 3

    def test_filters_by_sop_id(self, db_session: Session) -> None:
        store = SopStore(db_session)
        store.record_execution("sop-1", status="success", duration_s=1.0, steps_completed=1, steps_total=1)
        store.record_execution("sop-2", status="success", duration_s=2.0, steps_completed=1, steps_total=1)

        results = store.list_executions("sop-1")
        assert len(results) == 1
        assert results[0].sop_id == "sop-1"

    def test_respects_limit(self, db_session: Session) -> None:
        store = SopStore(db_session)
        for i in range(5):
            store.record_execution("sop-1", status="success", duration_s=float(i), steps_completed=1, steps_total=1)

        results = store.list_executions(limit=3)
        assert len(results) == 3

    def test_empty_result(self, db_session: Session) -> None:
        store = SopStore(db_session)
        assert store.list_executions("nonexistent") == []


class TestGetLatest:
    """get_latest() tests."""

    def test_returns_most_recent(self, db_session: Session) -> None:
        store = SopStore(db_session)
        store.record_execution("sop-1", status="success", duration_s=1.0, steps_completed=1, steps_total=1, run_at="2026-01-01T00:00:00Z")
        store.record_execution("sop-1", status="failure", duration_s=2.0, steps_completed=0, steps_total=1, run_at="2026-01-02T00:00:00Z")

        latest = store.get_latest("sop-1")
        assert latest is not None
        assert latest.status == "failure"

    def test_returns_none_when_empty(self, db_session: Session) -> None:
        store = SopStore(db_session)
        assert store.get_latest("nonexistent") is None


class TestGetStats:
    """get_stats() tests."""

    def test_empty_stats(self, db_session: Session) -> None:
        store = SopStore(db_session)
        stats = store.get_stats("nonexistent")
        assert stats == {"sop_id": "nonexistent", "total_runs": 0}

    def test_computes_stats(self, db_session: Session) -> None:
        store = SopStore(db_session)
        store.record_execution("sop-1", status="success", duration_s=1.0, steps_completed=1, steps_total=1, run_at="2026-01-01T00:00:00Z")
        store.record_execution("sop-1", status="failure", duration_s=2.0, steps_completed=0, steps_total=1, run_at="2026-01-02T00:00:00Z")
        store.record_execution("sop-1", status="success", duration_s=3.0, steps_completed=1, steps_total=1, run_at="2026-01-03T00:00:00Z")

        stats = store.get_stats("sop-1")
        assert stats["total_runs"] == 3
        assert stats["success_count"] == 2
        assert stats["failure_count"] == 1
        assert stats["success_rate"] == pytest.approx(2 / 3)
        assert stats["last_status"] == "success"
        assert stats["last_run_at"] == "2026-01-03T00:00:00Z"
