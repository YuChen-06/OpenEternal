from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from openeternal.cli.app import app
from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.migrations import CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY

runner = CliRunner()


def _set_data_dir(monkeypatch, tmp_path: Path) -> Path:
    data_dir = tmp_path / ".openeternal"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(data_dir / "db" / "openeternal.db"))
    return data_dir


def test_db_migrate_help_describes_current_claim_relations_unique_gate() -> None:
    result = runner.invoke(app, ["db", "migrate", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "--claim-relations-unique" in output
    assert "Explicitly run the" in output
    assert "claim_relations UNIQUE/FK" in output
    assert "migration gate" in output
    assert "preflight readiness" in output
    assert "already-applied" in output
    assert "future claim_relations" not in output


def test_db_doctor_help_describes_broader_audit_surface() -> None:
    result = runner.invoke(app, ["db", "doctor", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "broader audit / hygiene visibility" in output
    assert "drift and warnings" in output
    assert "--strict" in output
    assert "explicit claim_relations migration gate" in output
    assert "audit warnings are" in output
    assert "migration readiness" in output


def test_db_preflight_help_describes_read_only_claim_relations_gate() -> None:
    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--help"])

    assert result.exit_code == 0
    output = result.stdout
    assert "read-only claim_relations UNIQUE/FK migration preflight" in output
    assert "blocked/ready/already_applied readiness" in output
    assert "backup requirement" in output
    assert "mutation boundary" in output
    assert "--strict" in output
    assert "never mutates schema or data" in output
    assert "read-only preflight" in output
    assert "never executes" in output
    assert "migration." in output


def _init_legacy_evidence_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE evidence (
              id TEXT PRIMARY KEY,
              content TEXT NOT NULL,
              source TEXT NOT NULL UNIQUE,
              captured_at TEXT NOT NULL,
              ingested_at TEXT NULL,
              type TEXT NOT NULL,
              metadata_json TEXT NOT NULL,
              is_deleted INTEGER NOT NULL DEFAULT 0,
              deleted_at TEXT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO evidence(
              id, content, source, captured_at, ingested_at, type, metadata_json, is_deleted
            )
            VALUES (
              'ev-001', 'legacy content', 'legacy://ev-001', '2026-04-01T00:00:00Z',
              '2026-04-01T00:00:00Z', 'text', '{}', 0
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _insert_evidence_row(
    path: Path,
    *,
    evidence_id: str,
    content: str,
    source: str,
    captured_at: str,
    ingested_at: str,
    evidence_type: str,
    metadata_json: str,
) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            INSERT INTO evidence(
              id, content, source, captured_at, ingested_at, type, metadata_json, is_deleted
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                evidence_id,
                content,
                source,
                captured_at,
                ingested_at,
                evidence_type,
                metadata_json,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _insert_claim_row(
    path: Path,
    *,
    claim_id: str,
    entity_key: str,
    content: str,
    claim_type: str = "fact",
    confidence: float = 0.8,
    evidence_ids: str = "[]",
    created_at: str = "2026-04-03T00:00:00Z",
) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            INSERT INTO claim(
              id, claim_type, entity_key, content, confidence, evidence_ids, state, created_at,
              superseded_by, metadata_json, memory_level, last_accessed_at, access_count,
              expires_at, promoted_from
            )
            VALUES (?, ?, ?, ?, ?, ?, 'active', ?, NULL, NULL, 'working', NULL, 0, NULL, NULL)
            """,
            (
                claim_id,
                claim_type,
                entity_key,
                content,
                confidence,
                evidence_ids,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _insert_claim_relation_row(
    path: Path,
    *,
    relation_id: str,
    source_claim_id: str,
    target_claim_id: str,
    relation_type: str,
    confidence: float = 0.5,
    evidence_ids: str = "[]",
    inferred_by: str = "system",
    created_at: str = "2026-04-03T00:00:00Z",
    updated_at: str = "2026-04-03T00:00:00Z",
) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            INSERT INTO claim_relations(
              id, source_claim_id, target_claim_id, relation_type, confidence, evidence_ids,
              inferred_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                relation_id,
                source_claim_id,
                target_claim_id,
                relation_type,
                confidence,
                evidence_ids,
                inferred_by,
                created_at,
                updated_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _claim_relations_foreign_keys(path: Path) -> list[tuple[str, str]]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("PRAGMA foreign_key_list(claim_relations)").fetchall()
    finally:
        conn.close()
    return [(str(row[3]), str(row[2])) for row in rows]


def _claim_relations_unique_indexes(path: Path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("PRAGMA index_list(claim_relations)").fetchall()
    finally:
        conn.close()
    return [
        str(row[1])
        for row in rows
        if int(row[2]) == 1 and not str(row[1]).startswith("sqlite_autoindex_")
    ]


def test_db_migrate_uses_canonical_db_dir_and_creates_identity_tables(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    result = runner.invoke(app, ["db", "migrate"])
    assert result.exit_code == 0

    payload = json.loads(result.stdout)
    expected = (data_dir / "db" / "openeternal.db").resolve()
    assert Path(payload["resolved_db_path"]) == expected
    assert Path(payload["canonical_db_path"]) == expected
    assert payload["schema_version"] == 1

    conn = sqlite3.connect(expected)
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        conn.close()

    for table_name in ("user", "person", "platform_identity", "person_alias", "schema_version"):
        assert table_name in tables
    assert _claim_relations_foreign_keys(expected) == []
    assert _claim_relations_unique_indexes(expected) == []


def test_db_doctor_reports_legacy_db_and_alias_file_drift(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    legacy_db = data_dir / "core" / "main.db"
    legacy_db.parent.mkdir(parents=True, exist_ok=True)
    sqlite3.connect(legacy_db).close()
    (data_dir / "people_aliases.json").write_text('{"person:test":["Test"]}', encoding="utf-8")

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    result = runner.invoke(app, ["db", "doctor"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    warnings = payload["warnings"]

    assert payload["ok"] is False
    assert any("legacy database still exists" in warning for warning in warnings)
    assert any("person_alias table is empty" in warning for warning in warnings)


def test_db_status_does_not_mutate_external_sqlite_file(tmp_path: Path) -> None:
    db_path = tmp_path / "external.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE sentinel (id INTEGER PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO sentinel(note) VALUES ('ok')")
        conn.commit()
    finally:
        conn.close()

    size_before = db_path.stat().st_size
    result = runner.invoke(app, ["db", "status", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["db_exists"] is True
    assert payload["schema_version"] is None

    conn = sqlite3.connect(db_path)
    try:
        schema_version = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ).fetchone()
    finally:
        conn.close()

    assert schema_version is None
    assert db_path.stat().st_size == size_before


def test_db_preflight_claim_relations_unique_does_not_mutate_external_sqlite_file(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "external.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE sentinel (id INTEGER PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO sentinel(note) VALUES ('ok')")
        conn.commit()
    finally:
        conn.close()

    size_before = db_path.stat().st_size
    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is False
    assert payload["schema_contract_enforced"] is False
    assert payload["ready_for_unique_migration"] is False
    assert payload["schema_version"] is None
    assert Path(payload["canonical_db_path"]) != db_path.resolve()
    assert payload["resolved_db_is_canonical"] is False
    assert payload["requires_backup"] is False
    assert payload["audit_target_has_relevant_tables"] is False
    assert payload["missing_required_tables"] == ["claim", "claim_relations"]
    assert payload["blocking_reasons"] == [
        "required tables missing: claim, claim_relations",
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
    ]
    assert payload["mutation_boundary"] == {
        "preflight_is_read_only": True,
        "real_migration_executed": False,
        "data_cleanup_executed": False,
        "allowed_mutating_preparation_commands": [
            "uv run openeternal db backup",
        ],
    }
    assert payload["recommended_steps"] == [
        "switch to canonical_db_path before treating this target as ready_for_unique_migration",
        "confirm the target DB is canonical_db_path",
        "create a fresh backup with `uv run openeternal db backup` before any real migration",
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; explicit migration still "
            "gates on preflight readiness"
        ),
        "run `uv run openeternal db preflight-claim-relations-unique --json --strict` until blocking_reasons is empty",
        "execute `uv run openeternal db migrate --claim-relations-unique` as the separate explicit DDL step; this preflight never mutates schema or data",
    ]

    conn = sqlite3.connect(db_path)
    try:
        schema_version = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ).fetchone()
    finally:
        conn.close()

    assert schema_version is None
    assert db_path.stat().st_size == size_before


def test_db_migrate_claim_relations_unique_rejects_non_canonical_db(tmp_path: Path) -> None:
    db_path = tmp_path / "external.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE claim (
              id TEXT PRIMARY KEY,
              claim_type TEXT NOT NULL,
              entity_key TEXT NOT NULL,
              content TEXT NOT NULL,
              confidence FLOAT NOT NULL,
              evidence_ids TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'active',
              created_at TEXT NOT NULL,
              superseded_by TEXT NULL,
              metadata_json TEXT NULL,
              memory_level TEXT NOT NULL DEFAULT 'working',
              last_accessed_at TEXT NULL,
              access_count INTEGER NOT NULL DEFAULT 0,
              expires_at TEXT NULL,
              promoted_from TEXT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE claim_relations (
              id TEXT PRIMARY KEY,
              source_claim_id TEXT NOT NULL,
              target_claim_id TEXT NOT NULL,
              relation_type TEXT NOT NULL,
              confidence FLOAT NOT NULL DEFAULT 0.5,
              evidence_ids TEXT NULL,
              inferred_by TEXT NOT NULL DEFAULT 'system',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    result = runner.invoke(app, ["db", "migrate", "--db", str(db_path), "--claim-relations-unique"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["explicit_migration_gate"]["requested"] is True
    assert payload["explicit_migration_gate"]["migration_key"] == "claim_relations_unique"
    assert "only allowed on canonical_db_path" in payload["explicit_migration_gate"]["reason"]


def test_db_preflight_claim_relations_unique_blocks_clean_non_canonical_db(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "external-clean.db"
    session = open_session(str(db_path))
    session.close()

    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is False
    assert payload["ready_for_unique_migration"] is False
    assert payload["resolved_db_is_canonical"] is False
    assert payload["blocking_reasons"] == [
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
    ]
    assert payload["recommended_steps"] == [
        "switch to canonical_db_path before treating this target as ready_for_unique_migration",
        "confirm the target DB is canonical_db_path",
        "create a fresh backup with `uv run openeternal db backup` before any real migration",
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; explicit migration still "
            "gates on preflight readiness"
        ),
        "run `uv run openeternal db preflight-claim-relations-unique --json --strict` until blocking_reasons is empty",
        "execute `uv run openeternal db migrate --claim-relations-unique` as the separate explicit DDL step; this preflight never mutates schema or data",
    ]

    strict_result = runner.invoke(
        app,
        ["db", "preflight-claim-relations-unique", "--db", str(db_path), "--strict"],
    )
    assert strict_result.exit_code == 1
    strict_payload = json.loads(strict_result.stdout)
    assert strict_payload["ready_for_unique_migration"] is False


def test_db_migrate_claim_relations_unique_rejects_not_ready_canonical_db(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_claim_row(
        target_db,
        claim_id="claim:source",
        entity_key="person:alice",
        content="Alice works at Example",
    )
    _insert_claim_row(
        target_db,
        claim_id="claim:target",
        entity_key="company:example",
        content="Example employs Alice",
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-1",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-2",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
    )

    result = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["preflight"]["ready_for_unique_migration"] is False
    assert "ready_for_unique_migration=true" in payload["explicit_migration_gate"]["reason"]


def test_db_migrate_claim_relations_unique_executes_registered_migration(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    target_db = data_dir / "db" / "openeternal.db"
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    result = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["preflight"]["migration_state"] == "ready"
    assert payload["preflight"]["already_applied"] is False
    assert payload["preflight"]["ready_for_unique_migration"] is True
    assert payload["applied_migrations"] == [
        {
            "version": 4,
            "name": "claim_relations_unique_fk",
            "explicit_key": "claim_relations_unique",
        },
        {
            "version": 11,
            "name": "dream_column",
        },
        {
            "version": 12,
            "name": "bridge",
        },
        {
            "version": 13,
            "name": "conversation_is_pinned",
        },
        {
            "version": 14,
            "name": "claim_validity_columns",
        },
        {
            "version": 15,
            "name": "message_files_json",
        },
        {
            "version": 16,
            "name": "composite_indexes",
        },
        {
            "version": 17,
            "name": "performance_indexes",
        },
    ]
    assert payload["schema_version"] == 17
    assert payload["explicit_migration_gate"] == {
        "requested": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "executed": True,
        "already_applied": False,
    }
    assert payload["post_migration_audit"] == {
        "resolved_db_path": str(target_db.resolve()),
        "canonical_db_path": str(target_db.resolve()),
        "schema_version": 17,
        "latest_schema_version": 17,
        "migration_key": "claim_relations_unique",
        "available": True,
        "verification_state": "verified",
        "schema_contract_enforced": True,
        "directed_edge_unique_enforced": True,
        "endpoint_foreign_keys_enforced": True,
        "unique_index_names": ["uq_claim_relations_directed_edge"],
        "foreign_key_targets": [
            {"from": "target_claim_id", "table": "claim"},
            {"from": "source_claim_id", "table": "claim"},
        ],
    }

    assert sorted(_claim_relations_foreign_keys(target_db)) == [
        ("source_claim_id", "claim"),
        ("target_claim_id", "claim"),
    ]
    assert _claim_relations_unique_indexes(target_db) == ["uq_claim_relations_directed_edge"]


def test_db_preflight_claim_relations_unique_reports_already_applied_after_explicit_migration(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0
    explicit = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert explicit.exit_code == 0

    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--strict"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["migration_state"] == "already_applied"
    assert payload["already_applied"] is True
    assert payload["schema_contract_enforced"] is True
    assert payload["ready_for_unique_migration"] is False
    assert payload["requires_backup"] is False
    assert payload["audit_target_has_relevant_tables"] is True
    assert payload["explicit_execution"] == {
        "required": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "already_applied": True,
        "execution_required": False,
    }
    assert payload["recommended_steps"] == [
        "confirm the target DB is canonical_db_path",
        "rerunning `uv run openeternal db migrate --claim-relations-unique` should remain a no-op on this canonical DB",
        "use the no-op migrate output post_migration_audit as the migrated-schema receipt when a fresh receipt is needed",
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; doctor strict is not the "
            "migrated-schema verifier and may fail on unrelated warnings"
        ),
        "no explicit UNIQUE/FK migration is required; claim_relations already enforces the migrated schema contract",
    ]


def test_db_preflight_claim_relations_unique_strict_blocks_non_canonical_already_applied_db(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "external-already-applied.db"
    reset_db_runtime(str(db_path))
    prepare_database(
        str(db_path),
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--db", str(db_path)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is True
    assert payload["ready_for_unique_migration"] is False
    assert payload["resolved_db_is_canonical"] is False
    assert payload["blocking_reasons"] == [
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
    ]
    assert payload["recommended_steps"] == [
        (
            "do not treat this non-canonical target as an explicit migration success path, "
            "even though the migrated schema contract is already present"
        ),
        "switch to canonical_db_path before treating this target as migration_state=already_applied",
        (
            "rerun `uv run openeternal db preflight-claim-relations-unique --json --strict` "
            "on the canonical DB before any explicit migration decision"
        ),
        (
            "use `uv run openeternal db migrate --claim-relations-unique` on the "
            "canonical DB for a no-op post_migration_audit receipt if already_applied persists"
        ),
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; doctor strict is not the "
            "migrated-schema verifier and may fail on unrelated warnings"
        ),
    ]

    strict_result = runner.invoke(
        app,
        ["db", "preflight-claim-relations-unique", "--db", str(db_path), "--strict"],
    )
    assert strict_result.exit_code == 1
    strict_payload = json.loads(strict_result.stdout)
    assert strict_payload["already_applied"] is True
    assert strict_payload["ok"] is False

    migrate_result = runner.invoke(
        app,
        ["db", "migrate", "--db", str(db_path), "--claim-relations-unique"],
    )
    assert migrate_result.exit_code == 1
    migrate_payload = json.loads(migrate_result.stdout)
    assert migrate_payload["preflight"]["already_applied"] is True
    assert migrate_payload["preflight"]["resolved_db_is_canonical"] is False
    assert (
        "only allowed on canonical_db_path" in migrate_payload["explicit_migration_gate"]["reason"]
    )


def test_db_migrate_claim_relations_unique_is_noop_when_already_applied(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0
    explicit = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert explicit.exit_code == 0

    result = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["applied_migrations"] == []
    assert payload["schema_version"] == 17
    assert payload["preflight"]["migration_state"] == "already_applied"
    assert payload["preflight"]["already_applied"] is True
    assert payload["explicit_migration_gate"] == {
        "requested": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "executed": False,
        "already_applied": True,
        "reason": (
            "claim_relations UNIQUE/FK migration is already applied on the "
            "resolved canonical DB; no new DDL was executed"
        ),
    }
    target_db = data_dir / "db" / "openeternal.db"
    assert payload["post_migration_audit"] == {
        "resolved_db_path": str(target_db.resolve()),
        "canonical_db_path": str(target_db.resolve()),
        "schema_version": 17,
        "latest_schema_version": 17,
        "migration_key": "claim_relations_unique",
        "available": True,
        "verification_state": "verified",
        "schema_contract_enforced": True,
        "directed_edge_unique_enforced": True,
        "endpoint_foreign_keys_enforced": True,
        "unique_index_names": ["uq_claim_relations_directed_edge"],
        "foreign_key_targets": [
            {"from": "target_claim_id", "table": "claim"},
            {"from": "source_claim_id", "table": "claim"},
        ],
    }


def test_db_import_legacy_copies_evidence(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    source_db = tmp_path / "legacy.db"
    _init_legacy_evidence_db(source_db)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    result = runner.invoke(app, ["db", "import-legacy", "--from", str(source_db)])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["copied_tables"]["evidence"]["rows_inserted"] == 1

    target_db = data_dir / "db" / "openeternal.db"
    conn = sqlite3.connect(target_db)
    try:
        count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_db_backup_writes_copy_under_exports(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_evidence_row(
        target_db,
        evidence_id="ev-backup",
        content="backup me",
        source="text://backup",
        captured_at="2026-04-03T00:00:00Z",
        ingested_at="2026-04-03T00:00:00Z",
        evidence_type="text",
        metadata_json="{}",
    )

    result = runner.invoke(app, ["db", "backup"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    backup_path = Path(payload["backup_path"])
    assert payload["ok"] is True
    assert Path(payload["source_db"]) == target_db.resolve()
    assert backup_path.exists()
    assert backup_path.parent == (data_dir / "exports" / "backups").resolve()
    assert payload["bytes"] > 0

    conn = sqlite3.connect(backup_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_db_restore_requires_force_and_restores_backup(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_evidence_row(
        target_db,
        evidence_id="ev-before-restore",
        content="original row",
        source="text://original",
        captured_at="2026-04-03T00:00:00Z",
        ingested_at="2026-04-03T00:00:00Z",
        evidence_type="text",
        metadata_json="{}",
    )

    backup_result = runner.invoke(app, ["db", "backup"])
    assert backup_result.exit_code == 0
    backup_payload = json.loads(backup_result.stdout)
    backup_path = Path(backup_payload["backup_path"])

    _insert_evidence_row(
        target_db,
        evidence_id="ev-after-backup",
        content="row to remove",
        source="text://after-backup",
        captured_at="2026-04-03T00:00:01Z",
        ingested_at="2026-04-03T00:00:01Z",
        evidence_type="text",
        metadata_json="{}",
    )

    blocked = runner.invoke(app, ["db", "restore", "--from", str(backup_path)])
    assert blocked.exit_code != 0
    assert "--force" in f"{blocked.stdout}\n{blocked.stderr}"

    restored = runner.invoke(
        app,
        ["db", "restore", "--from", str(backup_path), "--force"],
    )
    assert restored.exit_code == 0
    payload = json.loads(restored.stdout)
    assert payload["ok"] is True
    assert Path(payload["backup_path"]) == backup_path.resolve()
    assert Path(payload["restored_db"]) == target_db.resolve()
    assert payload["bytes"] > 0

    conn = sqlite3.connect(target_db)
    try:
        rows = conn.execute("SELECT source FROM evidence ORDER BY source ASC").fetchall()
        audit_rows = conn.execute(
            "SELECT command_group, command_name, status FROM operation_log "
            "WHERE command_group = 'db' AND command_name = 'restore'"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [("text://original",)]
    assert audit_rows == [("db", "restore", "success")]


def test_db_doctor_reports_evidence_schema_drift_and_media_descriptor_gaps(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_evidence_row(
        target_db,
        evidence_id="ev-wechat-legacy",
        content="legacy system message",
        source="wechat:wechat:legacy-room:msg-001",
        captured_at="2026-04-03T00:00:00Z",
        ingested_at="2026-04-03T00:00:00Z",
        evidence_type="chat_unknown",
        metadata_json=json.dumps(
            {
                "chat_name": "Legacy Room",
                "chat_type": "group",
                "platform": "wechat",
                "msg_type_name": "unknown",
                "sender_id": "wxid_legacy",
                "sender_name": "Legacy Sender",
                "is_self": False,
                "source_file": ".openeternal\\sources\\chat\\wechat\\legacy.jsonl",
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    _insert_evidence_row(
        target_db,
        evidence_id="ev-wechat-current",
        content="current system message",
        source="wechat:wechat:legacy-room:msg-002",
        captured_at="2026-04-03T00:00:01Z",
        ingested_at="2026-04-03T00:00:01Z",
        evidence_type="chat_system",
        metadata_json=json.dumps(
            {
                "chat_name": "Legacy Room",
                "chat_type": "group",
                "platform": "wechat",
                "msg_type_name": "system",
                "sender": {
                    "platform": "wechat",
                    "platform_user_id": "wxid_current",
                    "account_name": "Current Sender",
                    "is_self": False,
                },
                "source_file": str(
                    (data_dir / "sources" / "chat" / "wechat" / "current.jsonl").resolve()
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    _insert_evidence_row(
        target_db,
        evidence_id="ev-image-gap",
        content="image file broken.jpg.",
        source="D:/Photos/broken.jpg",
        captured_at="2026-04-03T00:00:02Z",
        ingested_at="2026-04-03T00:00:02Z",
        evidence_type="image",
        metadata_json=json.dumps(
            {
                "path": "D:/Photos/broken.jpg",
                "size": 1024,
                "mtime": 1712102400.0,
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )

    result = runner.invoke(app, ["db", "doctor"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False

    wechat_audit = payload["evidence_audits"]["wechat"]
    assert wechat_audit["total_count"] == 2
    assert wechat_audit["legacy_flat_sender_count"] == 1
    assert wechat_audit["chat_unknown_type_count"] == 1
    assert wechat_audit["unknown_msg_type_name_count"] == 1
    assert wechat_audit["relative_source_file_count"] == 1
    assert wechat_audit["absolute_source_file_count"] == 1
    assert wechat_audit["has_schema_drift"] is True
    assert wechat_audit["has_mixed_source_file_styles"] is True

    local_media_audit = payload["evidence_audits"]["local_media"]
    assert local_media_audit["total_count"] == 1
    assert local_media_audit["missing_core_descriptor_count"] == 1
    assert local_media_audit["missing_meta_block_count"] == 1
    assert local_media_audit["missing_mime_type_count"] == 1
    assert local_media_audit["has_descriptor_gaps"] is True

    warnings = payload["warnings"]
    assert any("legacy flat sender fields" in warning for warning in warnings)
    assert any("legacy unknown message typing" in warning for warning in warnings)
    assert any("mixed relative and absolute path styles" in warning for warning in warnings)
    assert any(
        "local_media evidence is missing core descriptor fields" in warning for warning in warnings
    )


def test_db_doctor_reports_claim_relations_integrity_audit(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_claim_row(
        target_db,
        claim_id="claim:source",
        entity_key="person:alice",
        content="Alice works at Example",
    )
    _insert_claim_row(
        target_db,
        claim_id="claim:target",
        entity_key="company:example",
        content="Example employs Alice",
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-1",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
        confidence=0.8,
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-2",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
        confidence=0.7,
        inferred_by="llm",
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:orphan",
        source_claim_id="claim:source",
        target_claim_id="claim:missing",
        relation_type="IMPLIES",
        confidence=0.6,
    )

    result = runner.invoke(app, ["db", "doctor"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    audit = payload["claim_relations_audit"]

    assert payload["ok"] is False
    assert audit["available"] is True
    assert audit["relation_row_count"] == 3
    assert audit["duplicate_directed_edge_group_count"] == 1
    assert audit["duplicate_directed_edge_row_count"] == 2
    assert audit["duplicate_directed_edge_samples"] == [
        {
            "source_claim_id": "claim:source",
            "target_claim_id": "claim:target",
            "relation_type": "RELATED_TO",
            "row_count": 2,
            "relation_ids": ["rel:dup-1", "rel:dup-2"],
        }
    ]
    assert audit["orphan_relation_count"] == 1
    assert audit["orphan_endpoint_count"] == 1
    assert audit["orphan_relation_samples"] == [
        {
            "relation_id": "rel:orphan",
            "source_claim_id": "claim:source",
            "target_claim_id": "claim:missing",
            "relation_type": "IMPLIES",
            "missing_endpoints": ["target"],
        }
    ]

    warnings = payload["warnings"]
    assert any("duplicate directed edges" in warning for warning in warnings)
    assert any("references missing claim rows" in warning for warning in warnings)


def test_db_preflight_claim_relations_unique_reports_ready(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    result = runner.invoke(app, ["db", "preflight-claim-relations-unique"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["migration_state"] == "ready"
    assert payload["already_applied"] is False
    assert payload["schema_contract_enforced"] is False
    assert payload["ready_for_unique_migration"] is True
    assert Path(payload["resolved_db_path"]) == target_db.resolve()
    assert Path(payload["canonical_db_path"]) == target_db.resolve()
    assert payload["resolved_db_is_canonical"] is True
    assert payload["requires_backup"] is True
    assert payload["audit_target_has_relevant_tables"] is True
    assert payload["claim_relations_row_count"] == 0
    assert payload["duplicate_directed_edge_group_count"] == 0
    assert payload["orphan_endpoint_count"] == 0
    assert payload["blocking_reasons"] == []
    assert payload["mutation_boundary"] == {
        "preflight_is_read_only": True,
        "real_migration_executed": False,
        "data_cleanup_executed": False,
        "allowed_mutating_preparation_commands": [
            "uv run openeternal db backup",
        ],
    }
    assert payload["recommended_steps"] == [
        "confirm the target DB is canonical_db_path",
        "create a fresh backup with `uv run openeternal db backup` before any real migration",
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; explicit migration still "
            "gates on preflight readiness"
        ),
        "run `uv run openeternal db preflight-claim-relations-unique --json --strict` until blocking_reasons is empty",
        "execute `uv run openeternal db migrate --claim-relations-unique` as the separate explicit DDL step; this preflight never mutates schema or data",
    ]


def test_db_doctor_strict_failure_does_not_block_ready_canonical_claim_relations_migration(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    legacy_db = data_dir / "core" / "main.db"
    legacy_db.parent.mkdir(parents=True, exist_ok=True)
    sqlite3.connect(legacy_db).close()

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    doctor_result = runner.invoke(app, ["db", "doctor", "--strict"])
    assert doctor_result.exit_code == 1
    doctor_payload = json.loads(doctor_result.stdout)
    assert doctor_payload["ok"] is False
    assert any("legacy database still exists" in warning for warning in doctor_payload["warnings"])

    preflight_result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--strict"])
    assert preflight_result.exit_code == 0
    preflight_payload = json.loads(preflight_result.stdout)
    assert preflight_payload["ok"] is True
    assert preflight_payload["migration_state"] == "ready"
    assert preflight_payload["ready_for_unique_migration"] is True

    explicit_result = runner.invoke(app, ["db", "migrate", "--claim-relations-unique"])
    assert explicit_result.exit_code == 0
    explicit_payload = json.loads(explicit_result.stdout)
    assert explicit_payload["ok"] is True
    assert explicit_payload["preflight"]["migration_state"] == "ready"
    assert explicit_payload["preflight"]["ready_for_unique_migration"] is True
    assert explicit_payload["applied_migrations"] == [
        {
            "version": 4,
            "name": "claim_relations_unique_fk",
            "explicit_key": "claim_relations_unique",
        },
        {
            "version": 11,
            "name": "dream_column",
        },
        {
            "version": 12,
            "name": "bridge",
        },
        {
            "version": 13,
            "name": "conversation_is_pinned",
        },
        {
            "version": 14,
            "name": "claim_validity_columns",
        },
        {
            "version": 15,
            "name": "message_files_json",
        },
        {
            "version": 16,
            "name": "composite_indexes",
        },
        {
            "version": 17,
            "name": "performance_indexes",
        },
    ]


def test_db_preflight_claim_relations_unique_strict_blocks_on_integrity_issues(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)

    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    target_db = data_dir / "db" / "openeternal.db"
    _insert_claim_row(
        target_db,
        claim_id="claim:source",
        entity_key="person:alice",
        content="Alice works at Example",
    )
    _insert_claim_row(
        target_db,
        claim_id="claim:target",
        entity_key="company:example",
        content="Example employs Alice",
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-1",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
        confidence=0.8,
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:dup-2",
        source_claim_id="claim:source",
        target_claim_id="claim:target",
        relation_type="RELATED_TO",
        confidence=0.7,
    )
    _insert_claim_relation_row(
        target_db,
        relation_id="rel:orphan",
        source_claim_id="claim:source",
        target_claim_id="claim:missing",
        relation_type="IMPLIES",
        confidence=0.6,
    )

    result = runner.invoke(app, ["db", "preflight-claim-relations-unique", "--strict"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is False
    assert payload["schema_contract_enforced"] is False
    assert payload["ready_for_unique_migration"] is False
    assert Path(payload["canonical_db_path"]) == target_db.resolve()
    assert payload["resolved_db_is_canonical"] is True
    assert payload["blocking_reasons"] == [
        "duplicate directed edges must be cleared before unique migration",
        "orphan claim relation endpoints must be cleared before unique migration",
    ]
    assert payload["mutation_boundary"] == {
        "preflight_is_read_only": True,
        "real_migration_executed": False,
        "data_cleanup_executed": False,
        "allowed_mutating_preparation_commands": [
            "uv run openeternal db backup",
        ],
    }


def _seed_wechat_evidence(db_path: Path, rows: list[dict]) -> None:
    """Insert wechat-sourced evidence rows with metadata_json."""
    conn = sqlite3.connect(db_path)
    try:
        for r in rows:
            conn.execute(
                """
                INSERT INTO evidence(
                  id, content, source, captured_at, ingested_at, type, metadata_json, is_deleted
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    r["id"],
                    r.get("content", ""),
                    r["source"],
                    r.get("captured_at", "2026-05-01T00:00:00Z"),
                    r.get("ingested_at", "2026-05-01T00:00:01Z"),
                    r.get("type", "chat_text"),
                    json.dumps(r.get("metadata", {}), ensure_ascii=False),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def test_db_resolve_senders_help() -> None:
    result = runner.invoke(app, ["db", "resolve-senders", "--help"])

    assert result.exit_code == 0
    assert "--status" in result.stdout
    assert "--dry-run" in result.stdout
    assert "--batch" in result.stdout
    assert "--offset" in result.stdout
    assert "--limit" in result.stdout
    assert "--json" in result.stdout


def test_db_resolve_senders_status_empty_db(tmp_path: Path) -> None:
    db_path = tmp_path / "resolve-empty.db"
    prepare_database(str(db_path))

    result = runner.invoke(app, ["db", "resolve-senders", "--status", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "total_sampled=0" in result.output
    assert "coverage_pct=0%" in result.output


def test_db_resolve_senders_status_json_empty(tmp_path: Path) -> None:
    db_path = tmp_path / "resolve-json-empty.db"
    prepare_database(str(db_path))

    result = runner.invoke(
        app, ["db", "resolve-senders", "--status", "--json", "--db", str(db_path)]
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["total_sampled"] == 0
    assert payload["with_people_bound"] == 0
    assert payload["coverage_pct"] == 0


def test_db_resolve_senders_status_with_data(tmp_path: Path) -> None:
    db_path = tmp_path / "resolve-data.db"
    prepare_database(str(db_path))
    _seed_wechat_evidence(
        db_path,
        [
            {
                "id": "ev-wc-1",
                "source": "wechat:msg/001",
                "metadata": {
                    "sender": {"platform": "wechat", "platform_user_id": "wxid_aaa"},
                    "people": ["person:alice"],
                },
            },
            {
                "id": "ev-wc-2",
                "source": "wechat:msg/002",
                "metadata": {
                    "sender": {"platform": "wechat", "platform_user_id": "wxid_bbb"},
                },
            },
            {
                "id": "ev-wc-3",
                "source": "wechat:msg/003",
                "metadata": {"_parse_error": True},
            },
        ],
    )

    result = runner.invoke(app, ["db", "resolve-senders", "--status", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "total_sampled=3" in result.output
    assert "with_people_bound=1" in result.output
    assert "without_people=2" in result.output
    assert "metadata_parse_error" in result.output


def test_db_resolve_senders_status_json_with_data(tmp_path: Path) -> None:
    db_path = tmp_path / "resolve-json-data.db"
    prepare_database(str(db_path))
    _seed_wechat_evidence(
        db_path,
        [
            {
                "id": "ev-wc-1",
                "source": "wechat:msg/001",
                "metadata": {
                    "sender": {"platform": "wechat", "platform_user_id": "wxid_aaa"},
                    "people": ["person:alice"],
                },
            },
            {
                "id": "ev-wc-2",
                "source": "wechat:msg/002",
                "metadata": {
                    "sender": {"platform": "wechat", "platform_user_id": "wxid_bbb"},
                },
            },
        ],
    )

    result = runner.invoke(
        app, ["db", "resolve-senders", "--status", "--json", "--db", str(db_path)]
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["total_sampled"] == 2
    assert payload["with_people_bound"] == 1
    assert payload["without_people"] == 1
    assert payload["coverage_pct"] == 50.0


def test_db_health_shows_stats(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    _insert_evidence_row(
        db_path,
        evidence_id="ev-health-1",
        content="health check evidence",
        source="text://health",
        captured_at="2026-05-01T00:00:00Z",
        ingested_at="2026-05-01T00:00:00Z",
        evidence_type="text",
        metadata_json="{}",
    )
    _insert_claim_row(
        db_path,
        claim_id="claim:health-1",
        entity_key="person:alice",
        content="Alice likes coffee",
    )

    result = runner.invoke(app, ["db", "health", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "Database health:" in result.output
    assert "Evidence:" in result.output
    assert "Claims:" in result.output
    assert "Relations:" in result.output
    assert "Coverage:" in result.output


def test_db_health_json_output(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    _insert_evidence_row(
        db_path,
        evidence_id="ev-health-json",
        content="json health evidence",
        source="text://health-json",
        captured_at="2026-05-01T00:00:00Z",
        ingested_at="2026-05-01T00:00:00Z",
        evidence_type="text",
        metadata_json="{}",
    )
    _insert_claim_row(
        db_path,
        claim_id="claim:health-json",
        entity_key="person:bob",
        content="Bob plays guitar",
    )

    result = runner.invoke(app, ["db", "health", "--db", str(db_path), "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["evidence"]["total"] == 1
    assert payload["evidence"]["active"] == 1
    assert payload["claims"]["total"] == 1
    assert payload["claims"]["active"] == 1
    assert payload["relations"]["total"] == 0
    assert payload["coverage_pct"] == 100.0


def test_db_resolve_senders_dry_run_no_modification(tmp_path: Path) -> None:
    db_path = tmp_path / "resolve-dryrun.db"
    prepare_database(str(db_path))
    _seed_wechat_evidence(
        db_path,
        [
            {
                "id": "ev-wc-1",
                "source": "wechat:msg/001",
                "metadata": {
                    "sender": {"platform": "wechat", "platform_user_id": "wxid_aaa"},
                },
            },
        ],
    )

    result = runner.invoke(
        app, ["db", "resolve-senders", "--dry-run", "--json", "--db", str(db_path)]
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert payload["rows_seen"] >= 1


def _seed_operation_log(db_path: Path, rows: list[dict]) -> None:
    """Insert operation_log rows with explicit timestamps."""
    conn = sqlite3.connect(db_path)
    try:
        for r in rows:
            conn.execute(
                """
                INSERT INTO operation_log(
                  id, timestamp, command_group, command_name, params_json,
                  duration_ms, status, error_message, rows_affected, source, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["id"],
                    r["timestamp"],
                    r.get("command_group", "test"),
                    r.get("command_name", "test-cmd"),
                    r.get("params_json"),
                    r.get("duration_ms", 100),
                    r.get("status", "success"),
                    r.get("error_message"),
                    r.get("rows_affected"),
                    r.get("source", "cli"),
                    r["timestamp"],
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _days_ago_iso(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


def _count_operation_log(db_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM operation_log").fetchone()[0]
    finally:
        conn.close()


def test_db_audit_log_cleanup_dry_run(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    baseline_count = _count_operation_log(db_path)
    _seed_operation_log(
        db_path,
        [
            {"id": "op-old-1", "timestamp": "2025-01-01T00:00:00"},
            {"id": "op-old-2", "timestamp": "2025-06-01T00:00:00"},
            {"id": "op-recent", "timestamp": _days_ago_iso(10)},
        ],
    )
    assert _count_operation_log(db_path) == baseline_count + 3

    result = runner.invoke(
        app, ["db", "audit-log-cleanup", "--days", "90", "--dry-run", "--db", str(db_path)]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["days"] == 90
    assert payload["would_delete"] == 2
    assert payload["deleted"] == 0

    # dry-run should not delete anything; +1 for the cleanup call itself being audited
    assert _count_operation_log(db_path) == baseline_count + 3 + 1


def test_db_audit_log_cleanup_deletes_old_entries(monkeypatch, tmp_path: Path) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    migrate = runner.invoke(app, ["db", "migrate"])
    assert migrate.exit_code == 0

    db_path = data_dir / "db" / "openeternal.db"
    baseline_count = _count_operation_log(db_path)
    _seed_operation_log(
        db_path,
        [
            {"id": "op-old-1", "timestamp": "2025-01-01T00:00:00"},
            {"id": "op-old-2", "timestamp": "2025-06-01T00:00:00"},
            {"id": "op-recent", "timestamp": _days_ago_iso(10)},
        ],
    )
    assert _count_operation_log(db_path) == baseline_count + 3

    result = runner.invoke(
        app, ["db", "audit-log-cleanup", "--days", "90", "--db", str(db_path)]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    assert payload["dry_run"] is False
    assert payload["would_delete"] == 2
    assert payload["deleted"] == 2

    # -2 old deleted, +1 for the cleanup call itself being audited
    assert _count_operation_log(db_path) == baseline_count + 3 - 2 + 1
