"""Tests for memory stats CLI command."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.commands.memory import memory_app

runner = CliRunner()


def _setup_db(tmp_path: Path) -> str:
    """Create a test database with all tables."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from openeternal.infrastructure.db.models import Base

    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    session.close()
    return str(db_path)


def _seed_claims(db_path: str, claims: list[dict]) -> None:
    """Insert test claims into the database."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from openeternal.core.memory.model import Claim
    from openeternal.infrastructure.db.claim_store import ClaimStore

    engine = create_engine(f"sqlite:///{db_path}")
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    store = ClaimStore(session)
    for c in claims:
        claim = Claim(
            id=c["id"],
            claim_type=c.get("claim_type", "fact"),
            entity_key=c.get("entity_key", "person:test"),
            content=c.get("content", "test content"),
            confidence=c.get("confidence", 0.9),
            evidence_ids=c.get("evidence_ids", [f"ev-{c['id']}"]),
            state=c.get("state", "active"),
            created_at=c.get("created_at", "2026-05-01T00:00:00Z"),
            memory_level=c.get("memory_level", "working"),
            access_count=c.get("access_count", 0),
        )
        store.insert(claim)
    session.commit()
    session.close()


def _seed_transitions(db_path: str, transitions: list[dict]) -> None:
    """Insert test transitions into the database."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from openeternal.infrastructure.db.models import MemoryLevelTransitionORM

    engine = create_engine(f"sqlite:///{db_path}")
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    for t in transitions:
        session.add(
            MemoryLevelTransitionORM(
                id=t["id"],
                claim_id=t["claim_id"],
                from_level=t["from_level"],
                to_level=t["to_level"],
                reason=t.get("reason", "auto_promote"),
                triggered_by=t.get("triggered_by", "system"),
                created_at=t["created_at"],
            )
        )
    session.commit()
    session.close()


class TestStatsHelp:
    def test_help_shows_options(self) -> None:
        result = runner.invoke(memory_app, ["stats", "--help"])
        assert result.exit_code == 0
        assert "--days" in result.output
        assert "--json" in result.output
        assert "--db" in result.output


class TestStatsLevelDistribution:
    def test_level_distribution_with_data(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_claims(
            db_path,
            [
                {"id": "c1", "memory_level": "session"},
                {"id": "c2", "memory_level": "session"},
                {"id": "c3", "memory_level": "working"},
                {"id": "c4", "memory_level": "long_term"},
                {"id": "c5", "memory_level": "long_term"},
                {"id": "c6", "memory_level": "long_term"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "session: 2" in result.output
        assert "working: 1" in result.output
        assert "long_term: 3" in result.output

    def test_level_distribution_empty(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "total=0" in result.output


class TestStatsStateDistribution:
    def test_state_distribution_with_data(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_claims(
            db_path,
            [
                {"id": "c1", "state": "active"},
                {"id": "c2", "state": "active"},
                {"id": "c3", "state": "active"},
                {"id": "c4", "state": "superseded"},
                {"id": "c5", "state": "flagged"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "active: 3" in result.output
        assert "superseded: 1" in result.output
        assert "flagged: 1" in result.output


class TestStatsTransitionLog:
    def test_transition_log_with_data(self, tmp_path: Path) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        t1 = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        t2 = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        t3 = (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

        db_path = _setup_db(tmp_path)
        _seed_transitions(
            db_path,
            [
                {
                    "id": "t1",
                    "claim_id": "c1",
                    "from_level": "session",
                    "to_level": "working",
                    "created_at": t1,
                },
                {
                    "id": "t2",
                    "claim_id": "c2",
                    "from_level": "session",
                    "to_level": "working",
                    "created_at": t2,
                },
                {
                    "id": "t3",
                    "claim_id": "c3",
                    "from_level": "working",
                    "to_level": "long_term",
                    "created_at": t3,
                },
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "session->working: 2" in result.output
        assert "working->long_term: 1" in result.output

    def test_transition_log_empty(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "(none)" in result.output


class TestStatsJsonOutput:
    def test_json_output(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_claims(
            db_path,
            [
                {"id": "c1", "memory_level": "session", "state": "active"},
                {"id": "c2", "memory_level": "working", "state": "active"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert "by_level" in data
        assert "by_state" in data
        assert "transitions" in data
        assert data["by_level"]["session"] == 1
        assert data["by_level"]["working"] == 1
        assert data["by_state"]["active"] == 2
        assert data["days"] == 7

    def test_json_output_empty(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert data["by_level"] == {}
        assert data["by_state"] == {}
        assert data["transitions"] == {}


def _seed_access_logs(db_path: str, entries: list[dict]) -> None:
    """Insert test access log entries."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from openeternal.infrastructure.db.models import MemoryAccessLogORM

    engine = create_engine(f"sqlite:///{db_path}")
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    for e in entries:
        session.add(
            MemoryAccessLogORM(
                id=e["id"],
                claim_id=e["claim_id"],
                access_type=e.get("access_type", "recall"),
                track_access=e.get("track_access", True),
                created_at=e["created_at"],
            )
        )
    session.commit()
    session.close()


class TestStatsAccessLog:
    def test_access_log_with_data(self, tmp_path: Path) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        t1 = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        t2 = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        t3 = (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

        db_path = _setup_db(tmp_path)
        _seed_access_logs(
            db_path,
            [
                {"id": "a1", "claim_id": "c1", "created_at": t1},
                {"id": "a2", "claim_id": "c1", "created_at": t2},
                {"id": "a3", "claim_id": "c2", "created_at": t3},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "c1: 2 accesses" in result.output
        assert "c2: 1 accesses" in result.output

    def test_access_log_empty(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "Top accessed claims" in result.output
        assert "(none)" in result.output

    def test_access_log_json(self, tmp_path: Path) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        t1 = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        db_path = _setup_db(tmp_path)
        _seed_access_logs(
            db_path,
            [
                {"id": "a1", "claim_id": "c1", "created_at": t1},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert "top_accessed" in data
        assert len(data["top_accessed"]) == 1
        assert data["top_accessed"][0]["claim_id"] == "c1"
        assert data["top_accessed"][0]["access_count"] == 1


class TestStatsDaysParam:
    def test_days_param_controls_transition_window(self, tmp_path: Path) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        recent = (now - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

        db_path = _setup_db(tmp_path)
        _seed_transitions(
            db_path,
            [
                {
                    "id": "t1",
                    "claim_id": "c1",
                    "from_level": "session",
                    "to_level": "working",
                    "created_at": old,
                },
                {
                    "id": "t2",
                    "claim_id": "c2",
                    "from_level": "working",
                    "to_level": "long_term",
                    "created_at": recent,
                },
            ],
        )
        # With days=1, only recent transition shows
        result = runner.invoke(memory_app, ["stats", "--days", "1", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert data["days"] == 1
        # Only the recent one should appear
        assert "working->long_term" in data["transitions"]

    def test_default_days_is_7(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert data["days"] == 7


def _seed_session_memories(db_path: str, entries: list[dict]) -> None:
    """Insert test session memory entries."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from openeternal.infrastructure.db.memory_store import SessionMemoryStore

    engine = create_engine(f"sqlite:///{db_path}")
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    store = SessionMemoryStore(session)
    for e in entries:
        row = store.add(
            session_id=e["session_id"],
            user_id=e.get("user_id", "user1"),
            content=e.get("content", "test"),
            memory_type=e.get("memory_type", "context"),
            ttl_minutes=e.get("ttl_minutes", 120),
        )
        if e.get("state") == "expired":
            row.state = "expired"
    session.commit()
    session.close()


class TestStatsSessionMemory:
    def test_session_memory_with_data(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_session_memories(
            db_path,
            [
                {"session_id": "s1", "content": "hello"},
                {"session_id": "s1", "content": "world"},
                {"session_id": "s2", "content": "foo"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "Session memory" in result.output
        assert "total: 3" in result.output
        assert "active: 3" in result.output
        assert "unique_sessions: 2" in result.output

    def test_session_memory_empty(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        result = runner.invoke(memory_app, ["stats", "--db", db_path])
        assert result.exit_code == 0
        assert "Session memory" in result.output
        assert "total: 0" in result.output

    def test_session_memory_json(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_session_memories(
            db_path,
            [
                {"session_id": "s1", "content": "hello"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert "session_memory" in data
        assert data["session_memory"]["total"] == 1
        assert data["session_memory"]["active"] == 1
        assert data["session_memory"]["unique_sessions"] == 1

    def test_session_memory_with_expired(self, tmp_path: Path) -> None:
        db_path = _setup_db(tmp_path)
        _seed_session_memories(
            db_path,
            [
                {"session_id": "s1", "content": "active one"},
                {"session_id": "s2", "content": "expired one", "state": "expired"},
            ],
        )
        result = runner.invoke(memory_app, ["stats", "--json", "--db", db_path])
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert data["session_memory"]["total"] == 2
        assert data["session_memory"]["active"] == 1
        assert data["session_memory"]["expired"] == 1
