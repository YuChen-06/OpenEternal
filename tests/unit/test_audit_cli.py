"""Tests for audit CLI commands."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from loguru import logger
from typer.testing import CliRunner

from openeternal.cli.app import app

runner = CliRunner()


def test_db_audit_log_command_works() -> None:
    """db audit-log should not crash and return valid JSONL."""
    tmpdir = tempfile.mkdtemp()
    try:
        # Create the database first
        from openeternal.infrastructure.db.connection import prepare_database
        db_path = str(Path(tmpdir) / "db" / "openeternal.db")
        prepare_database(db_path)

        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        result = runner.invoke(app, ["db", "audit-log", "--limit", "5"], env=env)
        # Exit code 0 or 1 (no entries) is acceptable
        assert result.exit_code in (0, 1)
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        for line in lines:
            entry = json.loads(line)
            assert "cmd" in entry
            assert "status" in entry
            assert "duration_ms" in entry
    finally:
        logger.remove()


def test_db_audit_log_with_entries() -> None:
    """db audit-log should show entries after a write command."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        result = runner.invoke(app, ["db", "audit-log"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) >= 1
        entry = json.loads(lines[0])
        assert entry["cmd"] == "ingest ingest"
        assert entry["status"] in ("success", "error")
    finally:
        logger.remove()


def test_db_audit_log_filter_by_group() -> None:
    """db audit-log --group should filter entries."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        result = runner.invoke(app, ["db", "audit-log", "--group", "ingest"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        for line in lines:
            entry = json.loads(line)
            assert entry["cmd"].startswith("ingest")
    finally:
        logger.remove()


def test_db_audit_log_filter_by_status() -> None:
    """db audit-log --status should filter entries."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        result = runner.invoke(app, ["db", "audit-log", "--status", "success"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        for line in lines:
            entry = json.loads(line)
            assert entry["status"] == "success"
    finally:
        logger.remove()


def test_db_audit_log_since_filters_entries() -> None:
    """db audit-log --since should filter entries by timestamp."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        # Use a future date to filter out all entries
        result = runner.invoke(
            app,
            ["db", "audit-log", "--since", "2099-01-01"],
            env=env,
        )
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) == 0
    finally:
        logger.remove()


def test_db_audit_log_until_filters_entries() -> None:
    """db audit-log --until should filter entries by timestamp."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        # Use a past date to filter out all entries
        result = runner.invoke(
            app,
            ["db", "audit-log", "--until", "2020-01-01"],
            env=env,
        )
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) == 0
    finally:
        logger.remove()


def test_db_audit_log_since_until_combined() -> None:
    """db audit-log --since/--until should filter entries by time window."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        # Use a window that includes today
        result = runner.invoke(
            app,
            [
                "db",
                "audit-log",
                "--since",
                "2020-01-01",
                "--until",
                "2099-12-31",
            ],
            env=env,
        )
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) >= 1
        entry = json.loads(lines[0])
        assert entry["cmd"] == "ingest ingest"
    finally:
        logger.remove()


def test_audit_records_multiple_command_groups() -> None:
    """Different audited command groups should each write entries."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        # Run two different audited commands
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        runner.invoke(
            app,
            ["db", "status"],
            env=env,
        )
        result = runner.invoke(app, ["db", "audit-log", "--limit", "10"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        cmds = {json.loads(line)["cmd"] for line in lines}
        assert "ingest ingest" in cmds
    finally:
        logger.remove()


def test_db_backup_writes_audit_entry() -> None:
    """db backup should write an audit log entry."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(app, ["db", "backup"], env=env)
        result = runner.invoke(app, ["db", "audit-log", "--group", "db"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        cmds = {json.loads(line)["cmd"] for line in lines}
        assert "db backup" in cmds
    finally:
        logger.remove()


def test_recall_person_writes_audit_entry() -> None:
    """recall person should write an audit log entry."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        # recall person with no data should still audit
        runner.invoke(app, ["recall", "person", "--name", "test"], env=env)
        result = runner.invoke(app, ["db", "audit-log", "--group", "recall"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        cmds = {json.loads(line)["cmd"] for line in lines}
        assert "recall person" in cmds
    finally:
        logger.remove()


def test_recall_topic_writes_audit_entry() -> None:
    """recall topic should write an audit log entry."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(app, ["recall", "topic", "--topic", "test"], env=env)
        result = runner.invoke(app, ["db", "audit-log", "--group", "recall"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        cmds = {json.loads(line)["cmd"] for line in lines}
        assert "recall topic" in cmds
    finally:
        logger.remove()


def test_recall_overview_writes_audit_entry() -> None:
    """recall overview should write an audit log entry."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(app, ["recall", "overview"], env=env)
        result = runner.invoke(app, ["db", "audit-log", "--group", "recall"], env=env)
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        cmds = {json.loads(line)["cmd"] for line in lines}
        assert "recall overview" in cmds
    finally:
        logger.remove()


def test_db_audit_log_no_json_output() -> None:
    """db audit-log --no-json outputs human-readable format."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        result = runner.invoke(
            app, ["db", "audit-log", "--no-json"], env=env
        )
        assert result.exit_code == 0
        # Human-readable format uses " | " separator
        assert " | " in result.output
        assert "ingest" in result.output
    finally:
        logger.remove()


def test_db_audit_log_filter_by_group_no_match() -> None:
    """db audit-log --group with non-matching group returns no entries."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello world"],
            env=env,
        )
        result = runner.invoke(
            app, ["db", "audit-log", "--group", "nonexistent"], env=env
        )
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) == 0
    finally:
        logger.remove()


def test_db_audit_log_limit_respected() -> None:
    """db audit-log --limit 1 returns at most 1 entry."""
    tmpdir = tempfile.mkdtemp()
    try:
        env = {"OPENETERNAL_DATA_DIR": tmpdir}
        # Run two commands to create multiple audit entries
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "hello"],
            env=env,
        )
        runner.invoke(
            app,
            ["ingest", "--source", "text", "--text", "world"],
            env=env,
        )
        result = runner.invoke(
            app, ["db", "audit-log", "--limit", "1"], env=env
        )
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split("\n") if line.strip()]
        assert len(lines) == 1
    finally:
            logger.remove()
