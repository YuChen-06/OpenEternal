"""Tests for entity CLI commands."""
from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app

runner = CliRunner()


def _set_data_dir(monkeypatch, tmp_path: Path) -> Path:
    data_dir = tmp_path / ".openeternal"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(data_dir / "db" / "openeternal.db"))
    return data_dir


def _seed_claims(db_path: Path, claims: list[dict]) -> None:
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        for c in claims:
            conn.execute(
                """
                INSERT INTO claim(
                  id, claim_type, entity_key, content, confidence, evidence_ids,
                  state, created_at, superseded_by, metadata_json, memory_level,
                  last_accessed_at, access_count, expires_at, promoted_from
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'working', NULL, 0, NULL, NULL)
                """,
                (
                    c["id"],
                    c.get("claim_type", "fact"),
                    c["entity_key"],
                    c.get("content", ""),
                    c.get("confidence", 0.8),
                    c.get("evidence_ids", "[]"),
                    c.get("state", "active"),
                    c.get("created_at", "2026-05-01T00:00:00Z"),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def test_entity_list_shows_entity_keys(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    _seed_claims(db_path, [
        {"id": "c1", "entity_key": "person:alice", "content": "Alice likes coffee"},
        {"id": "c2", "entity_key": "person:alice", "content": "Alice works at Example"},
        {"id": "c3", "entity_key": "person:bob", "content": "Bob plays guitar"},
    ])

    result = runner.invoke(app, ["entity", "list", "--db", str(db_path)])
    assert result.exit_code == 0
    lines = result.output.strip().split("\n")
    assert lines[0] == "ENTITY_KEY\tCLAIMS"
    assert "person:alice" in lines[1]
    assert "2" in lines[1]


def test_entity_list_json_output(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    _seed_claims(db_path, [
        {"id": "c1", "entity_key": "person:alice", "content": "Alice likes coffee"},
    ])

    result = runner.invoke(app, ["entity", "list", "--db", str(db_path), "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output.strip())
    assert payload["entity_key"] == "person:alice"
    assert payload["claim_count"] == 1


def test_entity_list_filter_by_namespace(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    _seed_claims(db_path, [
        {"id": "c1", "entity_key": "person:alice", "content": "Alice likes coffee"},
        {"id": "c2", "entity_key": "topic:coffee", "content": "Coffee is great"},
    ])

    result = runner.invoke(
        app, ["entity", "list", "--db", str(db_path), "--namespace", "topic"]
    )
    assert result.exit_code == 0
    assert "topic:coffee" in result.output
    assert "person:alice" not in result.output
