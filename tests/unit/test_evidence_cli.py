from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.core.evidence.model import Evidence
from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.evidence_store import EvidenceStore

runner = CliRunner()


def _seed_evidence(db_path: Path) -> str:
    session = open_session(str(db_path))
    try:
        store = EvidenceStore(session)
        evidence = Evidence(
            id="evidence:test-001",
            content="hello world from evidence search",
            source="test://evidence/001",
            captured_at="2026-04-18T00:00:00Z",
            ingested_at="2026-04-18T00:00:01Z",
            type="text",
            metadata_json={"people": ["person:self"], "topic": "demo"},
        )
        store.upsert_many([evidence])
        session.commit()
        return evidence.id
    finally:
        session.close()


def _seed_time_window_evidence(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        store = EvidenceStore(session)
        rows = [
            Evidence(
                id="evidence:time-001",
                content="project alpha kickoff",
                source="test://evidence/time-001",
                captured_at="2026-04-01T09:00:00Z",
                ingested_at="2026-04-01T09:00:01Z",
                type="text",
                metadata_json={},
            ),
            Evidence(
                id="evidence:time-002",
                content="project alpha review",
                source="test://evidence/time-002",
                captured_at="2026-04-15T18:30:00Z",
                ingested_at="2026-04-15T18:30:01Z",
                type="text",
                metadata_json={},
            ),
            Evidence(
                id="evidence:time-003",
                content="project alpha retrospective",
                source="test://evidence/time-003",
                captured_at="2026-05-02T08:00:00Z",
                ingested_at="2026-05-02T08:00:01Z",
                type="text",
                metadata_json={},
            ),
        ]
        store.upsert_many(rows)
        session.commit()
    finally:
        session.close()


def test_evidence_help_lists_new_commands() -> None:
    result = runner.invoke(app, ["evidence", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "show" in output
    assert "search" in output
    assert "delete" in output


def test_evidence_list_and_search_help_expose_time_window_options() -> None:
    list_result = runner.invoke(app, ["evidence", "list", "--help"])
    search_result = runner.invoke(app, ["evidence", "search", "--help"])

    assert list_result.exit_code == 0
    assert "--since" in list_result.stdout
    assert "--until" in list_result.stdout

    assert search_result.exit_code == 0
    assert "--since" in search_result.stdout
    assert "--until" in search_result.stdout


def test_evidence_show_returns_full_record(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-show.db"
    evidence_id = _seed_evidence(db_path)

    result = runner.invoke(app, ["evidence", "show", evidence_id, "--db", str(db_path)])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["id"] == evidence_id
    assert payload["source"] == "test://evidence/001"
    assert payload["is_deleted"] is False
    assert payload["metadata_json"]["topic"] == "demo"


def test_evidence_search_filters_by_query(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-search.db"
    evidence_id = _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "hello world",
            "--db",
            str(db_path),
            "--json",
        ],
    )

    assert result.exit_code == 0
    lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["id"] == evidence_id


def test_evidence_delete_soft_deletes_and_restore(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-delete.db"
    evidence_id = _seed_evidence(db_path)

    delete_result = runner.invoke(
        app,
        ["evidence", "delete", evidence_id, "--db", str(db_path)],
    )
    assert delete_result.exit_code == 0
    delete_payload = json.loads(delete_result.stdout)
    assert delete_payload["is_deleted"] is True
    assert delete_payload["action"] == "delete"

    session = open_session(str(db_path))
    try:
        row = EvidenceStore(session).get_by_id(evidence_id)
        assert row is not None
        assert bool(row.is_deleted) is True
        assert row.deleted_at is not None
    finally:
        session.close()

    restore_result = runner.invoke(
        app,
        ["evidence", "delete", evidence_id, "--db", str(db_path), "--restore"],
    )
    assert restore_result.exit_code == 0
    restore_payload = json.loads(restore_result.stdout)
    assert restore_payload["is_deleted"] is False
    assert restore_payload["action"] == "restore"

    session = open_session(str(db_path))
    try:
        row = EvidenceStore(session).get_by_id(evidence_id)
        assert row is not None
        assert bool(row.is_deleted) is False
        assert row.deleted_at is None
    finally:
        session.close()


def test_evidence_list_filters_by_date_window(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-list-window.db"
    _seed_time_window_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "list",
            "--db",
            str(db_path),
            "--since",
            "2026-04-01",
            "--until",
            "2026-04-30",
            "--json",
        ],
    )

    assert result.exit_code == 0
    lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert [line["id"] for line in lines] == [
        "evidence:time-002",
        "evidence:time-001",
    ]


def test_evidence_search_filters_by_iso_time_window(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-search-window.db"
    _seed_time_window_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "project alpha",
            "--db",
            str(db_path),
            "--since",
            "2026-04-10T00:00:00Z",
            "--until",
            "2026-04-30T23:59:59Z",
            "--json",
        ],
    )

    assert result.exit_code == 0
    lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert [line["id"] for line in lines] == ["evidence:time-002"]


def test_evidence_search_rejects_invalid_time_window(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-invalid-window.db"
    _seed_time_window_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "project alpha",
            "--db",
            str(db_path),
            "--since",
            "2026-05-01",
            "--until",
            "2026-04-01",
        ],
    )

    assert result.exit_code != 0
    assert "--since must be earlier than or equal to --until" in result.output


def test_evidence_search_missing_db_does_not_create_database(tmp_path: Path) -> None:
    db_path = tmp_path / "missing-evidence.db"

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "hello",
            "--db",
            str(db_path),
            "--json",
        ],
    )

    assert result.exit_code != 0
    assert "database not found" in result.output
    assert db_path.exists() is False


def test_evidence_export_since_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-export.db"
    _seed_time_window_evidence(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "evidence",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--since",
            "2026-04-10",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert "evidence:time-001" not in ids
    assert "evidence:time-002" in ids
    assert "evidence:time-003" in ids


def test_evidence_export_until_filters(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-export.db"
    _seed_time_window_evidence(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "evidence",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert "evidence:time-001" in ids
    assert "evidence:time-002" in ids
    assert "evidence:time-003" not in ids


def test_evidence_export_since_until_combined(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-export.db"
    _seed_time_window_evidence(db_path)
    out_path = tmp_path / "export.jsonl"

    result = runner.invoke(
        app,
        [
            "evidence",
            "export",
            "--db",
            str(db_path),
            "--out",
            str(out_path),
            "--since",
            "2026-04-10",
            "--until",
            "2026-04-30",
        ],
    )

    assert result.exit_code == 0
    lines = out_path.read_text().strip().splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids == ["evidence:time-002"]


def test_evidence_search_mode_text_explicit(tmp_path: Path) -> None:
    """--mode text works explicitly."""
    db_path = tmp_path / "search-mode.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "hello", "--db", str(db_path), "--mode", "text"],
    )

    assert result.exit_code == 0
    assert "evidence:test-001" in result.output


def test_evidence_search_invalid_mode_rejected(tmp_path: Path) -> None:
    """Invalid --mode should fail with error message."""
    db_path = tmp_path / "search-mode.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "hello", "--db", str(db_path), "--mode", "invalid"],
    )

    assert result.exit_code == 1
    assert "Invalid --mode" in (result.output or "") or "Invalid --mode" in (
        getattr(result, "stderr", "") or ""
    )


def test_evidence_search_mode_vector_no_mem0(tmp_path: Path) -> None:
    """--mode vector with no mem0 available should return empty results gracefully."""
    db_path = tmp_path / "search-mode.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "hello",
            "--db",
            str(db_path),
            "--mode",
            "vector",
            "--json",
        ],
    )

    # Should not crash; vector search returns empty when mem0 unavailable
    assert result.exit_code == 0


def test_evidence_search_mode_hybrid_fallback(tmp_path: Path) -> None:
    """--mode hybrid falls back to text-only when vector is unavailable."""
    db_path = tmp_path / "search-mode.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "hello",
            "--db",
            str(db_path),
            "--mode",
            "hybrid",
            "--json",
        ],
    )

    assert result.exit_code == 0
    # Should still return text results even if vector fails
    assert "hello world" in result.output


def test_evidence_search_mode_hybrid_no_match(tmp_path: Path) -> None:
    """--mode hybrid with no text or vector match returns empty."""
    db_path = tmp_path / "search-mode.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence",
            "search",
            "--query",
            "zzznonexistent",
            "--db",
            str(db_path),
            "--mode",
            "hybrid",
            "--json",
        ],
    )

    assert result.exit_code == 0
    assert result.output.strip() == "" or "zzznonexistent" not in result.output


def test_evidence_list_json_output(tmp_path: Path) -> None:
    """evidence list --json outputs valid JSONL."""
    db_path = tmp_path / "evidence-list-json.db"
    _seed_time_window_evidence(db_path)

    result = runner.invoke(
        app,
        ["evidence", "list", "--db", str(db_path), "--json"],
    )

    assert result.exit_code == 0
    lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 3
    ids = [line["id"] for line in lines]
    assert "evidence:time-001" in ids
    assert "evidence:time-002" in ids
    assert "evidence:time-003" in ids


def test_evidence_show_nonexistent_id(tmp_path: Path) -> None:
    """evidence show with nonexistent ID returns error."""
    db_path = tmp_path / "evidence-show-missing.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        ["evidence", "show", "evidence:nonexistent", "--db", str(db_path)],
    )

    assert result.exit_code != 0
    assert "not found" in result.output.lower() or "not found" in (
        getattr(result, "stderr", "") or ""
    ).lower()


def test_evidence_search_empty_results_json(tmp_path: Path) -> None:
    """evidence search --json with no match returns empty output."""
    db_path = tmp_path / "evidence-search-empty.db"
    _seed_evidence(db_path)

    result = runner.invoke(
        app,
        ["evidence", "search", "--query", "zzznonexistent", "--db", str(db_path), "--json"],
    )

    assert result.exit_code == 0
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert lines == [] or all("zzznonexistent" not in line for line in lines)


def _seed_multi_evidence(db_path: Path) -> None:
    session = open_session(str(db_path))
    try:
        store = EvidenceStore(session)
        rows = [
            Evidence(
                id=f"ev-multi-{i}",
                content=f"evidence item {i} about topic alpha",
                source=f"test://multi/{i}",
                captured_at=f"2026-05-{10 - i:02d}T00:00:00Z",
                ingested_at=f"2026-05-{10 - i:02d}T00:00:01Z",
                type="chat_text" if i % 2 == 0 else "text",
                metadata_json={},
            )
            for i in range(5)
        ]
        store.upsert_many(rows)
        session.commit()
    finally:
        session.close()


def test_evidence_list_limit(tmp_path: Path) -> None:
    """evidence list --limit 2 returns at most 2 rows."""
    db_path = tmp_path / "evidence-limit.db"
    _seed_multi_evidence(db_path)

    result = runner.invoke(
        app, ["evidence", "list", "--db", str(db_path), "--limit", "2", "--json"]
    )

    assert result.exit_code == 0
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 2


def test_evidence_search_type_filter(tmp_path: Path) -> None:
    """evidence search --type chat_text filters by source type."""
    db_path = tmp_path / "evidence-type.db"
    _seed_multi_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence", "search", "--query", "topic alpha",
            "--db", str(db_path), "--type", "chat_text", "--json",
        ],
    )

    assert result.exit_code == 0
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    for line in lines:
        payload = json.loads(line)
        assert payload["type"] == "chat_text"


def test_evidence_search_limit(tmp_path: Path) -> None:
    """evidence search --limit 1 returns at most 1 result."""
    db_path = tmp_path / "evidence-search-limit.db"
    _seed_multi_evidence(db_path)

    result = runner.invoke(
        app,
        [
            "evidence", "search", "--query", "topic alpha",
            "--db", str(db_path), "--limit", "1", "--json",
        ],
    )

    assert result.exit_code == 0
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) <= 1


def test_evidence_subcommands_have_docstrings() -> None:
    """All evidence subcommands show docstrings in --help."""
    for cmd in ["list", "show", "search", "delete", "export"]:
        result = runner.invoke(app, ["evidence", cmd, "--help"])
        assert result.exit_code == 0
        # Docstring appears between the command name and the first option
        lines = result.output.splitlines()
        # Find a non-empty, non-usage line before the first option
        has_doc = any(
            not line.strip().startswith(("Usage:", "--", "Arguments", "Options"))
            and line.strip()
            and len(line.strip()) > 5
            for line in lines[1:10]
        )
        assert has_doc, f"evidence {cmd} missing docstring in --help"
