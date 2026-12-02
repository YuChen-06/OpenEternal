"""Tests for SOP CLI commands (sop list, sop audit)."""
from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.cli.commands.sop import _sops_dir
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.sop_store import SopStore

runner = CliRunner()


def _seed_execution(
    db_path: str,
    sop_id: str = "test-sop",
    *,
    status: str = "success",
    steps_completed: int = 3,
    steps_total: int = 3,
) -> None:
    session = open_session(db_path)
    try:
        store = SopStore(session)
        store.record_execution(
            sop_id,
            status=status,
            duration_s=1.5,
            steps_completed=steps_completed,
            steps_total=steps_total,
            evidence_count=0,
        )
        session.commit()
    finally:
        session.close()


def test_sop_list_json(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    result = runner.invoke(app, ["sop", "list", "--json", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert isinstance(payload, list)
    sop_ids = [e["sop_id"] for e in payload]
    assert "wechat-daily-sync" in sop_ids


def test_sop_list_text(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    result = runner.invoke(app, ["sop", "list", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "wechat-daily-sync" in result.stdout


def test_sop_list_shows_execution_status(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    _seed_execution(str(db_path), sop_id="wechat-daily-sync")
    result = runner.invoke(app, ["sop", "list", "--json", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    ws = next(e for e in payload if e["sop_id"] == "wechat-daily-sync")
    assert ws["last_run_status"] == "success"
    assert ws["total_runs"] == 1


def test_sop_audit_json(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    _seed_execution(str(db_path), sop_id="wechat-daily-sync")
    result = runner.invoke(
        app,
        ["sop", "audit", "wechat-daily-sync", "--json", "--db", str(db_path)],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["stats"]["total_runs"] == 1
    assert len(payload["executions"]) == 1
    assert payload["executions"][0]["status"] == "success"


def test_sop_audit_text(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    _seed_execution(str(db_path), sop_id="wechat-daily-sync")
    result = runner.invoke(
        app,
        ["sop", "audit", "wechat-daily-sync", "--db", str(db_path)],
    )
    assert result.exit_code == 0
    assert "Total runs: 1" in result.stdout
    assert "success" in result.stdout


def test_sop_audit_no_executions(tmp_path: Path) -> None:
    db_path = tmp_path / "sop.db"
    result = runner.invoke(
        app,
        ["sop", "audit", "nonexistent", "--json", "--db", str(db_path)],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["stats"]["total_runs"] == 0
    assert payload["executions"] == []


def test_sop_resource_resolution_prefers_packaged_docs(tmp_path: Path) -> None:
    package = tmp_path / "site-packages" / "openeternal"
    command = package / "cli" / "commands" / "sop.py"
    command.parent.mkdir(parents=True)
    command.touch()
    (tmp_path / "docs" / "sops").mkdir(parents=True)
    (tmp_path / "pyproject.toml").touch()

    assert _sops_dir(command) == package / "_sops"
    (package / "_sops").mkdir()
    assert _sops_dir(command).is_dir()


def test_sop_resource_resolution_uses_checkout_docs(tmp_path: Path) -> None:
    command = tmp_path / "src" / "openeternal" / "cli" / "commands" / "sop.py"
    command.parent.mkdir(parents=True)
    command.touch()
    (tmp_path / "pyproject.toml").touch()
    assert _sops_dir(command) == tmp_path / "docs" / "sops"
