"""Tests for memory auto-maintain CLI command."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.commands.memory import memory_app

runner = CliRunner()


class TestAutoMaintainHelp:
    def test_help_shows_options(self) -> None:
        result = runner.invoke(memory_app, ["auto-maintain", "--help"])
        assert result.exit_code == 0
        assert "--interval" in result.output
        assert "--once" in result.output


class TestAutoMaintainOnce:
    def test_once_mode_runs_single_cycle(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        session.close()

        result = runner.invoke(
            memory_app,
            ["auto-maintain", "--once", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        assert "cycle 1" in result.output

    def test_once_mode_json_output(self, tmp_path: Path) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from openeternal.infrastructure.db.models import Base

        db_path = tmp_path / "test.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        session.close()

        result = runner.invoke(
            memory_app,
            ["auto-maintain", "--once", "--json", "--db", str(db_path)],
        )
        assert result.exit_code == 0
        data = json.loads(result.output.strip())
        assert data["ok"] is True
        assert data["cycle"] == 1


class TestAutoMaintainValidation:
    def test_invalid_interval(self) -> None:
        result = runner.invoke(
            memory_app,
            ["auto-maintain", "--interval", "0", "--once"],
        )
        assert result.exit_code != 0

    def test_invalid_promote_limit(self) -> None:
        result = runner.invoke(
            memory_app,
            ["auto-maintain", "--promote-limit", "0", "--once"],
        )
        assert result.exit_code != 0

    def test_invalid_demote_limit(self) -> None:
        result = runner.invoke(
            memory_app,
            ["auto-maintain", "--demote-limit", "0", "--once"],
        )
        assert result.exit_code != 0
