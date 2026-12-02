"""Unit tests for `openeternal init` CLI command."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import open_session, reset_db_runtime
from openeternal.infrastructure.db.models import (
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    PersonAliasORM,
    PersonORM,
)

runner = CliRunner()


@pytest.fixture(autouse=True)
def _reset_caches() -> None:
    """Clear engine/session caches between tests to avoid stale state."""
    reset_db_runtime()
    yield
    reset_db_runtime()


@pytest.mark.parametrize("options", [[], ["--no-demo"]])
def test_init_creates_database(tmp_path: Path, options: list[str]) -> None:
    db_path = tmp_path / "init_test.db"
    result = runner.invoke(app, ["init", "--db", str(db_path), *options])
    assert result.exit_code == 0
    assert db_path.exists()
    assert "Database initialized" in result.output
    assert "Demo data: skipped" in result.output

    with closing(sqlite3.connect(db_path)) as connection:
        for model in (EvidenceORM, ClaimORM, ClaimRelationORM, PersonORM, PersonAliasORM):
            assert not connection.execute(f'SELECT * FROM "{model.__tablename__}"').fetchall()


def test_init_demo_seeds_claims(tmp_path: Path) -> None:
    db_path = tmp_path / "init_demo.db"
    result = runner.invoke(app, ["init", "--db", str(db_path), "--demo"])
    assert result.exit_code == 0
    assert "Demo data:" in result.output
    assert "evidence" in result.output
    assert "claims" in result.output

    # Verify claims were actually written
    session = open_session(str(db_path))
    try:
        count = session.query(ClaimORM).count()
        assert count == 12
    finally:
        session.close()


def test_init_demo_seeds_evidence(tmp_path: Path) -> None:
    db_path = tmp_path / "init_ev.db"
    result = runner.invoke(app, ["init", "--db", str(db_path), "--demo"])
    assert result.exit_code == 0

    session = open_session(str(db_path))
    try:
        count = session.query(EvidenceORM).count()
        assert count == 5
    finally:
        session.close()


def test_init_demo_seeds_recallable_people_and_relations(tmp_path: Path) -> None:
    db_path = tmp_path / "init_recall.db"
    result = runner.invoke(app, ["init", "--db", str(db_path), "--demo", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["demo"]["relations"] == 3

    session = open_session(str(db_path))
    try:
        assert session.query(ClaimRelationORM).count() == 3
        assert session.query(PersonORM).count() == 3
        assert session.query(PersonAliasORM).count() == 3
        alice_evidence = [
            row
            for row in session.query(EvidenceORM).all()
            if "person:alice" in row.metadata_dict().get("people", [])
        ]
        assert len(alice_evidence) == 4
    finally:
        session.close()

    recall = runner.invoke(
        app,
        ["recall", "person", "--name", "Alice", "--db", str(db_path)],
    )
    assert recall.exit_code == 0
    assert json.loads(recall.output)["claim_count"] > 0


def test_init_json_output(tmp_path: Path) -> None:
    db_path = tmp_path / "init_json.db"
    result = runner.invoke(app, ["init", "--db", str(db_path), "--demo", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert "db_path" in payload
    assert "tables" in payload
    assert "demo" in payload
    assert payload["demo"]["claims"] == 12
    assert payload["demo"]["evidence"] == 5
    assert payload["demo"]["relations"] == 3


def test_init_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "init_idem.db"
    result1 = runner.invoke(app, ["init", "--db", str(db_path), "--demo"])
    assert result1.exit_code == 0

    # Second run should not fail (seed is idempotent)
    result2 = runner.invoke(app, ["init", "--db", str(db_path), "--demo"])
    assert result2.exit_code == 0

    # Claim count should still be 12 (no duplicates)
    session = open_session(str(db_path))
    try:
        count = session.query(ClaimORM).count()
        assert count == 12
    finally:
        session.close()


@pytest.mark.parametrize("with_previous_demo", [False, True])
def test_bare_init_preserves_populated_database(tmp_path: Path, with_previous_demo: bool) -> None:
    db_path = tmp_path / "populated.db"
    flag = "--demo" if with_previous_demo else "--no-demo"
    initialized = runner.invoke(app, ["init", "--db", str(db_path), flag])
    assert initialized.exit_code == 0

    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute(
            """INSERT INTO evidence
               (id, content, source, captured_at, type, metadata_json, is_deleted)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                "test-owned-evidence",
                "Synthetic notes that must not change",
                "test://owner-note",
                "2026-01-01T00:00:00+00:00",
                "text",
                '{"preserve": true}',
                0,
            ),
        )
        if with_previous_demo:
            edited = connection.execute(
                "UPDATE evidence SET content = ? WHERE id = ?",
                ("Synthetic user edit of the earlier demo", "demo-ev-001"),
            )
            assert edited.rowcount == 1
        connection.commit()
        before = tuple(connection.iterdump())

        result = runner.invoke(app, ["init", "--db", str(db_path), "--json"])
        assert result.exit_code == 0, result.output
        assert tuple(connection.iterdump()) == before
        assert json.loads(result.output)["demo"] is None
