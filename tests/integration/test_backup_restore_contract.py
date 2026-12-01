from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from openeternal.infrastructure.db import diagnostics
from openeternal.infrastructure.db.connection import prepare_database
from openeternal.infrastructure.db.diagnostics import backup_database, restore_database


def _snapshot(path: Path) -> dict[str, list[tuple[object, ...]]]:
    conn = sqlite3.connect(path)
    try:
        return {
            table: conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            for table in ("evidence", "claim", "claim_relations")
        }
    finally:
        conn.close()


def test_backup_restore_preserves_data_references_and_pre_restore_state(
    tmp_path: Path,
) -> None:
    target = tmp_path / "openeternal.db"
    backup = tmp_path / "release-backup.db"
    prepare_database(str(target))

    conn = sqlite3.connect(target)
    try:
        conn.executemany(
            """
            INSERT INTO evidence(
              id, content, source, captured_at, ingested_at, type,
              metadata_json, is_deleted, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "ev-1",
                    "primary evidence",
                    "test://ev-1",
                    "2026-07-13T00:00:00Z",
                    "2026-07-13T00:00:01Z",
                    "text",
                    '{"trace":{"line":7}}',
                    0,
                    None,
                ),
                (
                    "ev-2",
                    "soft deleted evidence",
                    "test://ev-2",
                    "2026-07-13T00:01:00Z",
                    "2026-07-13T00:01:01Z",
                    "text",
                    '{"reason":"contract"}',
                    1,
                    "2026-07-13T01:00:00Z",
                ),
            ],
        )
        conn.executemany(
            """
            INSERT INTO claim(
              id, claim_type, entity_key, content, confidence, evidence_ids,
              state, created_at, superseded_by, metadata_json, memory_level, access_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "cl-1",
                    "fact",
                    "project:rc",
                    "original claim",
                    0.9,
                    '["ev-1"]',
                    "superseded",
                    "2026-07-13T00:02:00Z",
                    "cl-2",
                    '{"review":"complete"}',
                    "working",
                    3,
                ),
                (
                    "cl-2",
                    "fact",
                    "project:rc",
                    "corrected claim",
                    0.95,
                    '["ev-1","ev-2"]',
                    "active",
                    "2026-07-13T00:03:00Z",
                    None,
                    '{"correction":true}',
                    "long_term",
                    1,
                ),
            ],
        )
        conn.execute(
            """
            INSERT INTO claim_relations(
              id, source_claim_id, target_claim_id, relation_type, confidence,
              evidence_ids, inferred_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "rel-1",
                "cl-1",
                "cl-2",
                "RELATED_TO",
                0.8,
                '["ev-1","ev-2"]',
                "user",
                "2026-07-13T00:04:00Z",
                "2026-07-13T00:05:00Z",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    expected = _snapshot(target)
    backup_database(db_path=str(target), out_path=backup)

    conn = sqlite3.connect(target)
    try:
        conn.execute("UPDATE evidence SET content = 'mutated after backup' WHERE id = 'ev-1'")
        conn.execute("DELETE FROM claim_relations")
        conn.commit()
    finally:
        conn.close()

    payload = restore_database(source_backup=backup, db_path=str(target))

    assert _snapshot(target) == expected
    safety_backup = Path(payload["safety_backup_path"])
    assert safety_backup.exists()
    safety_snapshot = _snapshot(safety_backup)
    assert safety_snapshot["evidence"][0][1] == "mutated after backup"
    assert safety_snapshot["claim_relations"] == []

    evidence_ids = {row[0] for row in expected["evidence"]}
    claim_ids = {row[0] for row in expected["claim"]}
    for claim in expected["claim"]:
        assert set(json.loads(str(claim[5]))) <= evidence_ids
        if claim[8] is not None:
            assert claim[8] in claim_ids
    for relation in expected["claim_relations"]:
        assert relation[1] in claim_ids
        assert relation[2] in claim_ids
        assert set(json.loads(str(relation[5]))) <= evidence_ids


def test_restore_replace_failure_keeps_original_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    target = tmp_path / "target.db"
    backup = tmp_path / "backup.db"
    for path, value in ((target, "original"), (backup, "replacement")):
        conn = sqlite3.connect(path)
        try:
            conn.execute("CREATE TABLE marker (value TEXT NOT NULL)")
            conn.execute("INSERT INTO marker(value) VALUES (?)", (value,))
            conn.commit()
        finally:
            conn.close()

    def fail_replace(_source: Path, _target: Path) -> None:
        raise OSError("simulated atomic replace failure")

    monkeypatch.setattr(diagnostics.os, "replace", fail_replace)

    with pytest.raises(OSError, match="simulated atomic replace failure"):
        restore_database(source_backup=backup, db_path=str(target))

    conn = sqlite3.connect(target)
    try:
        assert conn.execute("SELECT value FROM marker").fetchall() == [("original",)]
    finally:
        conn.close()
    assert list(tmp_path.glob(".target.db.restore-*.tmp")) == []
