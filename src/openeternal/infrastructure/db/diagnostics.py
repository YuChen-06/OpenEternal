from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openeternal.infrastructure.db._sql_utils import (
    validate_sql_identifier as _validate_sql_identifier,
)
from openeternal.infrastructure.db.migrations import (
    CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
    LATEST_SCHEMA_VERSION,
    explicit_migration_registered,
    inspect_schema_version,
)
from openeternal.infrastructure.paths import (
    get_data_dir,
    get_db_dir,
    get_exports_dir,
    get_sqlite_db_path,
)

EXPECTED_TABLES = (
    "evidence",
    "claim",
    "claim_relations",
    "conflict_audit",
    "session_memories",
    "memory_level_transitions",
    "user",
    "person",
    "platform_identity",
    "person_alias",
    "sop_execution_log",
    "memory_access_log",
    "operation_log",
    "conversation",
    "message",
)


def canonical_db_path() -> Path:
    return (get_db_dir() / "openeternal.db").resolve()


def legacy_db_path() -> Path:
    return (get_data_dir() / "core" / "main.db").resolve()


def alias_file_path() -> Path:
    return (get_data_dir() / "people_aliases.json").resolve()


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _count_rows(conn: sqlite3.Connection, table_name: str) -> int | None:
    if not _table_exists(conn, table_name):
        return None
    _validate_sql_identifier(table_name, label="table_name")
    row = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
    return int(row[0]) if row else 0


def _batch_row_counts(conn: sqlite3.Connection, table_names: list[str]) -> dict[str, int]:
    """Return row counts for multiple tables in a single UNION ALL query."""
    if not table_names:
        return {}
    for name in table_names:
        _validate_sql_identifier(name, label="table_name")
    union = " UNION ALL ".join(f"SELECT '{name}', COUNT(*) FROM {name}" for name in table_names)
    return {row[0]: int(row[1]) for row in conn.execute(union).fetchall()}


def _iter_evidence_rows(
    conn: sqlite3.Connection,
    *,
    where_clause: str,
    params: tuple[object, ...] = (),
) -> list[tuple[str, str, str, str]]:
    rows = conn.execute(
        f"SELECT source, type, content, metadata_json FROM evidence WHERE {where_clause}",
        params,
    ).fetchall()
    return [
        (
            str(row[0] or ""),
            str(row[1] or ""),
            str(row[2] or ""),
            str(row[3] or ""),
        )
        for row in rows
    ]


def _parse_metadata(metadata_json: str) -> dict[str, Any] | None:
    if not metadata_json.strip():
        return None
    try:
        payload = json.loads(metadata_json)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _append_sample(samples: list[Any], sample: Any, *, limit: int = 5) -> None:
    if len(samples) < limit:
        samples.append(sample)


def _is_positive_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _collect_wechat_evidence_audit(conn: sqlite3.Connection) -> dict[str, Any]:
    audit: dict[str, Any] = {
        "total_count": 0,
        "invalid_metadata_count": 0,
        "legacy_flat_sender_count": 0,
        "nested_sender_count": 0,
        "chat_unknown_type_count": 0,
        "unknown_msg_type_name_count": 0,
        "relative_source_file_count": 0,
        "absolute_source_file_count": 0,
        "drift_sample_sources": [],
    }

    for source, ev_type, _content, metadata_json in _iter_evidence_rows(
        conn,
        where_clause="source LIKE 'wechat:%'",
    ):
        audit["total_count"] += 1
        metadata = _parse_metadata(metadata_json)
        if metadata is None:
            audit["invalid_metadata_count"] += 1
            _append_sample(audit["drift_sample_sources"], source)
            continue

        sender = metadata.get("sender")
        has_nested_sender = isinstance(sender, dict)
        has_legacy_flat_sender = any(
            key in metadata for key in ("sender_id", "sender_name", "is_self")
        )
        msg_type_name = metadata.get("msg_type_name")
        source_file = metadata.get("source_file")

        if has_nested_sender:
            audit["nested_sender_count"] += 1
        if has_legacy_flat_sender:
            audit["legacy_flat_sender_count"] += 1
        if ev_type == "chat_unknown":
            audit["chat_unknown_type_count"] += 1
        if msg_type_name == "unknown":
            audit["unknown_msg_type_name_count"] += 1
        if isinstance(source_file, str) and source_file.strip():
            if Path(source_file).is_absolute():
                audit["absolute_source_file_count"] += 1
            else:
                audit["relative_source_file_count"] += 1

        if has_legacy_flat_sender or ev_type == "chat_unknown" or msg_type_name == "unknown":
            _append_sample(audit["drift_sample_sources"], source)

    audit["has_schema_drift"] = any(
        [
            audit["invalid_metadata_count"] > 0,
            audit["legacy_flat_sender_count"] > 0,
            audit["chat_unknown_type_count"] > 0,
            audit["unknown_msg_type_name_count"] > 0,
        ]
    )
    audit["has_mixed_source_file_styles"] = (
        audit["relative_source_file_count"] > 0 and audit["absolute_source_file_count"] > 0
    )
    return audit


def _collect_local_media_evidence_audit(conn: sqlite3.Connection) -> dict[str, Any]:
    audit: dict[str, Any] = {
        "total_count": 0,
        "invalid_metadata_count": 0,
        "missing_core_descriptor_count": 0,
        "missing_meta_block_count": 0,
        "missing_mime_type_count": 0,
        "parse_error_count": 0,
        "empty_content_count": 0,
        "descriptor_gap_samples": [],
    }

    for source, _ev_type, content, metadata_json in _iter_evidence_rows(
        conn,
        where_clause="type IN ('image', 'video')",
    ):
        audit["total_count"] += 1
        metadata = _parse_metadata(metadata_json)
        if metadata is None:
            audit["invalid_metadata_count"] += 1
            _append_sample(
                audit["descriptor_gap_samples"],
                {"source": source, "missing_fields": ["metadata_json"]},
            )
            continue

        missing_fields: list[str] = []
        if not isinstance(metadata.get("path"), str) or not metadata["path"].strip():
            missing_fields.append("path")
        if not _is_positive_number(metadata.get("size")):
            missing_fields.append("size")
        if not _is_positive_number(metadata.get("mtime")):
            missing_fields.append("mtime")
        if not isinstance(metadata.get("hash_fast"), str) or not metadata["hash_fast"].strip():
            missing_fields.append("hash_fast")

        meta_block = metadata.get("meta")
        if not isinstance(meta_block, dict):
            audit["missing_meta_block_count"] += 1
            missing_fields.append("meta")
            meta_block = {}

        mime_type = meta_block.get("mime_type")
        if not isinstance(mime_type, str) or not mime_type.strip():
            audit["missing_mime_type_count"] += 1
            missing_fields.append("meta.mime_type")
        if bool(meta_block.get("parse_error")):
            audit["parse_error_count"] += 1

        if not content.strip():
            audit["empty_content_count"] += 1
            missing_fields.append("content")

        if missing_fields:
            audit["missing_core_descriptor_count"] += 1
            _append_sample(
                audit["descriptor_gap_samples"],
                {"source": source, "missing_fields": missing_fields},
            )

    audit["has_descriptor_gaps"] = any(
        [
            audit["invalid_metadata_count"] > 0,
            audit["missing_core_descriptor_count"] > 0,
            audit["empty_content_count"] > 0,
        ]
    )
    return audit


def _collect_identity_audit(conn: sqlite3.Connection) -> dict[str, Any]:
    audit: dict[str, Any] = {
        "available": False,
        "user_count": 0,
        "person_count": 0,
        "platform_identity_count": 0,
        "person_alias_count": 0,
        "self_identity_count": 0,
        "platform_identity_platform_counts": {},
        "self_identity_platform_counts": {},
        "users_without_default_person_count": 0,
        "dangling_default_person_count": 0,
        "self_identity_mismatch_count": 0,
        "persons_without_platform_identity_count": 0,
        "persons_without_alias_count": 0,
        "alias_collision_count": 0,
        "alias_collision_samples": [],
        "has_integrity_issues": False,
    }

    required_tables = ("user", "person", "platform_identity", "person_alias")
    if not all(_table_exists(conn, table_name) for table_name in required_tables):
        return audit

    audit["available"] = True
    # Batch: count all identity tables in one query
    identity_counts = _batch_row_counts(
        conn, ["user", "person", "platform_identity", "person_alias"]
    )
    audit["user_count"] = identity_counts.get("user", 0)
    audit["person_count"] = identity_counts.get("person", 0)
    audit["platform_identity_count"] = identity_counts.get("platform_identity", 0)
    audit["person_alias_count"] = identity_counts.get("person_alias", 0)

    platform_counts = conn.execute(
        """
        SELECT platform, COUNT(*)
        FROM platform_identity
        GROUP BY platform
        ORDER BY platform ASC
        """
    ).fetchall()
    audit["platform_identity_platform_counts"] = {
        str(row[0]): int(row[1]) for row in platform_counts if row[0] is not None
    }

    self_platform_counts = conn.execute(
        """
        SELECT platform, COUNT(*)
        FROM platform_identity
        WHERE is_self = 1
        GROUP BY platform
        ORDER BY platform ASC
        """
    ).fetchall()
    audit["self_identity_platform_counts"] = {
        str(row[0]): int(row[1]) for row in self_platform_counts if row[0] is not None
    }
    audit["self_identity_count"] = sum(audit["self_identity_platform_counts"].values())

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM user
        WHERE default_person_id IS NULL OR TRIM(default_person_id) = ''
        """
    ).fetchone()
    audit["users_without_default_person_count"] = int(row[0]) if row else 0

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM user AS u
        LEFT JOIN person AS p
          ON p.id = u.default_person_id
        WHERE u.default_person_id IS NOT NULL
          AND TRIM(u.default_person_id) != ''
          AND p.id IS NULL
        """
    ).fetchone()
    audit["dangling_default_person_count"] = int(row[0]) if row else 0

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM platform_identity AS pi
        LEFT JOIN user AS u
          ON u.default_person_id = pi.person_id
        WHERE pi.is_self = 1
          AND u.id IS NULL
        """
    ).fetchone()
    audit["self_identity_mismatch_count"] = int(row[0]) if row else 0

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM person AS p
        LEFT JOIN platform_identity AS pi
          ON pi.person_id = p.id
        WHERE pi.id IS NULL
        """
    ).fetchone()
    audit["persons_without_platform_identity_count"] = int(row[0]) if row else 0

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM person AS p
        LEFT JOIN person_alias AS pa
          ON pa.person_id = p.id
        WHERE pa.person_id IS NULL
        """
    ).fetchone()
    audit["persons_without_alias_count"] = int(row[0]) if row else 0

    collisions = conn.execute(
        """
        SELECT alias, COUNT(DISTINCT person_id) AS person_count, GROUP_CONCAT(DISTINCT person_id)
        FROM person_alias
        GROUP BY alias
        HAVING COUNT(DISTINCT person_id) > 1
        ORDER BY person_count DESC, alias ASC
        """
    ).fetchall()
    audit["alias_collision_count"] = len(collisions)
    for alias, person_count, person_ids in collisions[:5]:
        audit["alias_collision_samples"].append(
            {
                "alias": str(alias),
                "person_count": int(person_count),
                "person_ids": sorted(
                    [
                        person_id.strip()
                        for person_id in str(person_ids or "").split(",")
                        if person_id and person_id.strip()
                    ]
                ),
            }
        )

    audit["has_integrity_issues"] = any(
        [
            audit["users_without_default_person_count"] > 0,
            audit["dangling_default_person_count"] > 0,
            audit["self_identity_mismatch_count"] > 0,
            audit["alias_collision_count"] > 0,
            any(count > 1 for count in audit["self_identity_platform_counts"].values()),
        ]
    )
    return audit


def _collect_evidence_integrity_audit(conn: sqlite3.Connection) -> dict[str, Any]:
    """Audit evidence_id references from claims for integrity.

    Checks:
    - Empty evidence_ids: claims whose evidence_ids is [] or unparseable
    - Dangling references: evidence_ids that point to non-existent evidence rows
    - Deleted references: evidence_ids that point to soft-deleted evidence rows
    """
    audit: dict[str, Any] = {
        "available": False,
        "total_claim_count": 0,
        "empty_evidence_ids_count": 0,
        "empty_evidence_ids_samples": [],
        "dangling_reference_count": 0,
        "dangling_reference_claim_count": 0,
        "dangling_reference_samples": [],
        "deleted_reference_count": 0,
        "deleted_reference_claim_count": 0,
        "deleted_reference_samples": [],
        "has_integrity_issues": False,
    }

    if not _table_exists(conn, "claim") or not _table_exists(conn, "evidence"):
        return audit

    audit["available"] = True

    # Collect all evidence IDs that exist in the evidence table
    evidence_rows = conn.execute("SELECT id FROM evidence").fetchall()
    existing_evidence_ids: set[str] = {str(row[0]) for row in evidence_rows}

    # Collect deleted evidence IDs (is_deleted = 1)
    deleted_rows = conn.execute("SELECT id FROM evidence WHERE is_deleted = 1").fetchall()
    deleted_evidence_ids: set[str] = {str(row[0]) for row in deleted_rows}

    # Scan all claims for evidence_ids integrity
    claim_rows = conn.execute("SELECT id, evidence_ids FROM claim").fetchall()
    audit["total_claim_count"] = len(claim_rows)

    for claim_id, raw_evidence_ids in claim_rows:
        # Parse evidence_ids
        evidence_ids: list[str] = []
        try:
            parsed = json.loads(raw_evidence_ids) if raw_evidence_ids else []
            if isinstance(parsed, list):
                evidence_ids = [str(eid) for eid in parsed if eid is not None]
        except (json.JSONDecodeError, TypeError):
            pass  # malformed evidence_ids treated as empty

        # Check empty evidence_ids
        if not evidence_ids:
            audit["empty_evidence_ids_count"] += 1
            _append_sample(audit["empty_evidence_ids_samples"], claim_id)
            continue

        # Check dangling references (evidence does not exist at all)
        dangling = [eid for eid in evidence_ids if eid not in existing_evidence_ids]
        if dangling:
            audit["dangling_reference_count"] += len(dangling)
            audit["dangling_reference_claim_count"] += 1
            _append_sample(
                audit["dangling_reference_samples"],
                {"claim_id": claim_id, "missing_evidence_ids": sorted(dangling)},
            )

        # Check deleted references (evidence exists but is soft-deleted)
        deleted_refs = [
            eid
            for eid in evidence_ids
            if eid in existing_evidence_ids and eid in deleted_evidence_ids
        ]
        if deleted_refs:
            audit["deleted_reference_count"] += len(deleted_refs)
            audit["deleted_reference_claim_count"] += 1
            _append_sample(
                audit["deleted_reference_samples"],
                {"claim_id": claim_id, "deleted_evidence_ids": sorted(deleted_refs)},
            )

    audit["has_integrity_issues"] = any(
        [
            audit["empty_evidence_ids_count"] > 0,
            audit["dangling_reference_count"] > 0,
            audit["deleted_reference_count"] > 0,
        ]
    )
    return audit


def _collect_claim_relations_audit(conn: sqlite3.Connection) -> dict[str, Any]:
    audit: dict[str, Any] = {
        "available": False,
        "relation_row_count": 0,
        "unique_index_names": [],
        "foreign_key_targets": [],
        "directed_edge_unique_enforced": False,
        "endpoint_foreign_keys_enforced": False,
        "schema_contract_enforced": False,
        "duplicate_directed_edge_group_count": 0,
        "duplicate_directed_edge_row_count": 0,
        "duplicate_directed_edge_samples": [],
        "orphan_relation_count": 0,
        "orphan_endpoint_count": 0,
        "orphan_relation_samples": [],
        "has_integrity_issues": False,
    }

    required_tables = ("claim", "claim_relations")
    if not all(_table_exists(conn, table_name) for table_name in required_tables):
        return audit

    audit["available"] = True
    audit["relation_row_count"] = _count_rows(conn, "claim_relations") or 0
    unique_indexes = conn.execute("PRAGMA index_list(claim_relations)").fetchall()
    audit["unique_index_names"] = [
        str(row[1])
        for row in unique_indexes
        if int(row[2]) == 1 and not str(row[1]).startswith("sqlite_autoindex_")
    ]
    foreign_key_rows = conn.execute("PRAGMA foreign_key_list(claim_relations)").fetchall()
    audit["foreign_key_targets"] = [
        {"from": str(row[3]), "table": str(row[2])} for row in foreign_key_rows
    ]
    audit["directed_edge_unique_enforced"] = (
        "uq_claim_relations_directed_edge" in audit["unique_index_names"]
    )
    fk_pairs = sorted((item["from"], item["table"]) for item in audit["foreign_key_targets"])
    audit["endpoint_foreign_keys_enforced"] = fk_pairs == [
        ("source_claim_id", "claim"),
        ("target_claim_id", "claim"),
    ]
    audit["schema_contract_enforced"] = bool(
        audit["directed_edge_unique_enforced"] and audit["endpoint_foreign_keys_enforced"]
    )

    duplicates = conn.execute(
        """
        SELECT
          source_claim_id,
          target_claim_id,
          relation_type,
          COUNT(*) AS row_count,
          GROUP_CONCAT(id) AS relation_ids
        FROM claim_relations
        GROUP BY source_claim_id, target_claim_id, relation_type
        HAVING COUNT(*) > 1
        ORDER BY row_count DESC, relation_type ASC, source_claim_id ASC, target_claim_id ASC
        """
    ).fetchall()
    audit["duplicate_directed_edge_group_count"] = len(duplicates)
    audit["duplicate_directed_edge_row_count"] = sum(int(row[3]) for row in duplicates)
    for source_claim_id, target_claim_id, relation_type, row_count, relation_ids in duplicates[:5]:
        audit["duplicate_directed_edge_samples"].append(
            {
                "source_claim_id": str(source_claim_id),
                "target_claim_id": str(target_claim_id),
                "relation_type": str(relation_type),
                "row_count": int(row_count),
                "relation_ids": sorted(
                    [
                        relation_id.strip()
                        for relation_id in str(relation_ids or "").split(",")
                        if relation_id and relation_id.strip()
                    ]
                ),
            }
        )

    orphan_rows = conn.execute(
        """
        SELECT
          cr.id,
          cr.source_claim_id,
          cr.target_claim_id,
          cr.relation_type,
          CASE WHEN source_claim.id IS NULL THEN 1 ELSE 0 END AS missing_source,
          CASE WHEN target_claim.id IS NULL THEN 1 ELSE 0 END AS missing_target
        FROM claim_relations AS cr
        LEFT JOIN claim AS source_claim
          ON source_claim.id = cr.source_claim_id
        LEFT JOIN claim AS target_claim
          ON target_claim.id = cr.target_claim_id
        WHERE source_claim.id IS NULL OR target_claim.id IS NULL
        ORDER BY cr.relation_type ASC, cr.id ASC
        """
    ).fetchall()
    audit["orphan_relation_count"] = len(orphan_rows)
    audit["orphan_endpoint_count"] = sum(int(row[4]) + int(row[5]) for row in orphan_rows)
    for (
        relation_id,
        source_claim_id,
        target_claim_id,
        relation_type,
        missing_source,
        missing_target,
    ) in orphan_rows[:5]:
        missing_endpoints: list[str] = []
        if int(missing_source):
            missing_endpoints.append("source")
        if int(missing_target):
            missing_endpoints.append("target")
        audit["orphan_relation_samples"].append(
            {
                "relation_id": str(relation_id),
                "source_claim_id": str(source_claim_id),
                "target_claim_id": str(target_claim_id),
                "relation_type": str(relation_type),
                "missing_endpoints": missing_endpoints,
            }
        )

    audit["has_integrity_issues"] = any(
        [
            audit["duplicate_directed_edge_group_count"] > 0,
            audit["orphan_endpoint_count"] > 0,
        ]
    )
    return audit


def collect_db_status(*, db_path: str | None = None) -> dict[str, Any]:
    resolved_db_path = get_sqlite_db_path(db_path, create_parent=False)
    canonical_path = canonical_db_path()
    legacy_path = legacy_db_path()
    alias_path = alias_file_path()
    env_db_path_raw = (os.getenv("OPENETERNAL_DB_PATH") or "").strip()
    env_db_path = Path(env_db_path_raw).expanduser().resolve() if env_db_path_raw else None

    status: dict[str, Any] = {
        "data_dir": str(get_data_dir().resolve()),
        "resolved_db_path": str(resolved_db_path),
        "canonical_db_path": str(canonical_path),
        "legacy_db_path": str(legacy_path),
        "alias_file_path": str(alias_path),
        "db_exists": resolved_db_path.exists(),
        "legacy_db_exists": legacy_path.exists(),
        "alias_file_exists": alias_path.exists(),
        "expected_tables": list(EXPECTED_TABLES),
        "tables": {},
        "counts": {},
        "evidence_audits": {},
        "evidence_integrity_audit": {},
        "claim_relations_audit": {},
        "warnings": [],
        "schema_version": None,
        "latest_schema_version": LATEST_SCHEMA_VERSION,
    }
    status["env_db_path"] = str(env_db_path) if env_db_path else None
    if db_path:
        status["cli_db_path"] = str(Path(db_path).expanduser().resolve())

    if not resolved_db_path.exists():
        status["warnings"].append("resolved database does not exist yet")
        return status

    status["schema_version"] = inspect_schema_version(resolved_db_path)
    conn = sqlite3.connect(resolved_db_path)
    try:
        # Batch: check which expected tables exist in one query
        existing_tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for table_name in EXPECTED_TABLES:
            status["tables"][table_name] = table_name in existing_tables

        # Batch: count rows for all existing expected tables in one query
        existing_expected = [t for t in EXPECTED_TABLES if t in existing_tables]
        counts = _batch_row_counts(conn, existing_expected)
        for table_name in EXPECTED_TABLES:
            status["counts"][table_name] = (
                counts.get(table_name) if status["tables"][table_name] else None
            )
        if status["tables"].get("evidence", False):
            status["evidence_audits"]["wechat"] = _collect_wechat_evidence_audit(conn)
            status["evidence_audits"]["local_media"] = _collect_local_media_evidence_audit(conn)
        status["identity_audit"] = _collect_identity_audit(conn)
        if status["tables"].get("claim", False):
            status["evidence_integrity_audit"] = _collect_evidence_integrity_audit(conn)
        status["claim_relations_audit"] = _collect_claim_relations_audit(conn)
    finally:
        conn.close()

    # Read runtime PRAGMAs in a separate short-lived connection
    def _read_pragmas(path: Path) -> dict[str, Any]:
        # Use the app's engine so the connect-event PRAGMAs are in effect
        import sqlite3
        from typing import cast

        from openeternal.infrastructure.db.session import create_sqlite_engine

        engine = create_sqlite_engine(str(path))
        # DB-API connection with PRAGMAs applied by event; cast for type checkers
        c = cast(sqlite3.Connection, engine.raw_connection())
        try:
            fk = c.execute("PRAGMA foreign_keys").fetchone()
            jm = c.execute("PRAGMA journal_mode").fetchone()
            bt = c.execute("PRAGMA busy_timeout").fetchone()
            sync = c.execute("PRAGMA synchronous").fetchone()
            return {
                "foreign_keys": int(fk[0]) if fk else 0,
                "journal_mode": str(jm[0]).lower() if jm and jm[0] is not None else "",
                "busy_timeout_ms": int(bt[0]) if bt else 0,
                "synchronous": int(sync[0]) if sync else None,
            }
        finally:
            c.close()
            engine.dispose()

    status["pragmas"] = _read_pragmas(resolved_db_path)
    # Add warnings based on PRAGMA states
    if status["pragmas"].get("foreign_keys") != 1:
        status["warnings"].append("sqlite foreign_keys is OFF; enable to enforce FK integrity")
    if status["pragmas"].get("journal_mode") != "wal":
        status["warnings"].append("sqlite journal_mode is not WAL; concurrency may suffer")
    if (status["pragmas"].get("busy_timeout_ms") or 0) <= 0:
        status["warnings"].append(
            "sqlite busy_timeout is not set; risk of 'database is locked' under load"
        )

    if resolved_db_path != canonical_path:
        status["warnings"].append("resolved database path does not match canonical default path")
    if env_db_path and env_db_path != canonical_path:
        status["warnings"].append("OPENETERNAL_DB_PATH is overriding the canonical default path")
    if legacy_path.exists():
        status["warnings"].append("legacy database still exists under .openeternal/core/main.db")
    if alias_path.exists() and not status["tables"].get("person_alias", False):
        status["warnings"].append("legacy alias file exists but person_alias table is missing")
    if alias_path.exists() and (status["counts"].get("person_alias") in (None, 0)):
        status["warnings"].append("legacy alias file exists but person_alias table is empty")
    if (status["counts"].get("evidence") or 0) >= 100 and (status["counts"].get("claim") or 0) == 0:
        status["warnings"].append("evidence count is high while claim count is still zero")
    missing_identity_tables = [
        name
        for name in ("user", "person", "platform_identity", "person_alias")
        if not status["tables"].get(name, False)
    ]
    if missing_identity_tables:
        status["warnings"].append(
            "identity schema is incomplete: " + ", ".join(missing_identity_tables)
        )
    identity_audit = status.get("identity_audit", {})
    if identity_audit.get("users_without_default_person_count", 0) > 0:
        status["warnings"].append("one or more users are missing default_person_id")
    if identity_audit.get("dangling_default_person_count", 0) > 0:
        status["warnings"].append("user.default_person_id references a missing person row")
    if identity_audit.get("self_identity_mismatch_count", 0) > 0:
        status["warnings"].append(
            "self platform identities are not anchored to any user.default_person_id"
        )
    if identity_audit.get("alias_collision_count", 0) > 0:
        status["warnings"].append(
            "person_alias contains ambiguous alias collisions across multiple persons"
        )
    for platform, count in (identity_audit.get("self_identity_platform_counts", {}) or {}).items():
        if int(count) > 1:
            status["warnings"].append(
                f"multiple self platform identities exist for platform={platform}"
            )

    wechat_audit = status["evidence_audits"].get("wechat", {})
    if wechat_audit.get("legacy_flat_sender_count", 0) > 0:
        status["warnings"].append(
            "wechat evidence metadata still includes legacy flat sender fields; "
            "schema normalization is pending"
        )
    if (
        wechat_audit.get("chat_unknown_type_count", 0) > 0
        or wechat_audit.get("unknown_msg_type_name_count", 0) > 0
    ):
        status["warnings"].append(
            "wechat evidence still contains legacy unknown message typing; "
            "reingest or migration is needed"
        )
    if wechat_audit.get("has_mixed_source_file_styles", False):
        status["warnings"].append(
            "wechat evidence source_file uses mixed relative and absolute path styles"
        )

    local_media_audit = status["evidence_audits"].get("local_media", {})
    if local_media_audit.get("missing_core_descriptor_count", 0) > 0:
        status["warnings"].append(
            "local_media evidence is missing core descriptor fields; metadata rigor is incomplete"
        )

    claim_relations_audit = status.get("claim_relations_audit", {})
    if int(status.get("schema_version") or 0) >= 4 and not claim_relations_audit.get(
        "schema_contract_enforced", False
    ):
        status["warnings"].append(
            "claim_relations schema_version indicates UNIQUE/FK migration should be applied, "
            "but the enforced schema contract is not visible"
        )
    if claim_relations_audit.get("duplicate_directed_edge_group_count", 0) > 0:
        status["warnings"].append(
            "claim_relations contains duplicate directed edges for the same "
            "source_claim_id/target_claim_id/relation_type"
        )
    if claim_relations_audit.get("orphan_endpoint_count", 0) > 0:
        status["warnings"].append(
            "claim_relations references missing claim rows via source_claim_id/target_claim_id"
        )

    evidence_integrity_audit = status.get("evidence_integrity_audit", {})
    if evidence_integrity_audit.get("empty_evidence_ids_count", 0) > 0:
        status["warnings"].append(
            f"claims with empty evidence_ids: "
            f"{evidence_integrity_audit['empty_evidence_ids_count']}"
        )
    if evidence_integrity_audit.get("dangling_reference_count", 0) > 0:
        status["warnings"].append(
            f"claims reference missing evidence rows: "
            f"{evidence_integrity_audit['dangling_reference_count']} dangling "
            f"references across "
            f"{evidence_integrity_audit['dangling_reference_claim_count']} claims"
        )
    if evidence_integrity_audit.get("deleted_reference_count", 0) > 0:
        status["warnings"].append(
            f"claims reference soft-deleted evidence: "
            f"{evidence_integrity_audit['deleted_reference_count']} deleted "
            f"references across "
            f"{evidence_integrity_audit['deleted_reference_claim_count']} claims"
        )

    return status


def doctor_database(*, db_path: str | None = None) -> dict[str, Any]:
    status = collect_db_status(db_path=db_path)
    status["ok"] = status["db_exists"] and not status["warnings"]
    return status


def doctor_evidence_integrity(
    *,
    db_path: str | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Run evidence integrity audit and return a focused dry-run report.

    The report is read-only: no mutations are performed.

    When ``strict=True`` the report's ``ok`` field is ``False`` whenever any
    integrity issue is detected (empty evidence_ids, dangling references, or
    deleted references), even if ``doctor_database`` would not set warnings
    for them.

    Report schema (always returned)::

        {
            "ok": bool,
            "strict": bool,
            "resolved_db_path": str,
            "db_exists": bool,
            "available": bool,
            "total_claim_count": int,
            "empty_evidence_ids_count": int,
            "empty_evidence_ids_samples": list[str],
            "dangling_reference_count": int,
            "dangling_reference_claim_count": int,
            "dangling_reference_samples": list[dict],
            "deleted_reference_count": int,
            "deleted_reference_claim_count": int,
            "deleted_reference_samples": list[dict],
            "has_integrity_issues": bool,
            "warnings": list[str],
        }
    """
    resolved_db_path = get_sqlite_db_path(db_path, create_parent=False)

    payload: dict[str, Any] = {
        "ok": True,
        "strict": strict,
        "resolved_db_path": str(resolved_db_path),
        "db_exists": resolved_db_path.exists(),
        "available": False,
        "total_claim_count": 0,
        "empty_evidence_ids_count": 0,
        "empty_evidence_ids_samples": [],
        "dangling_reference_count": 0,
        "dangling_reference_claim_count": 0,
        "dangling_reference_samples": [],
        "deleted_reference_count": 0,
        "deleted_reference_claim_count": 0,
        "deleted_reference_samples": [],
        "has_integrity_issues": False,
        "warnings": [],
    }

    if not resolved_db_path.exists():
        payload["ok"] = False
        payload["warnings"].append("resolved database does not exist yet")
        return payload

    conn = sqlite3.connect(resolved_db_path)
    try:
        audit = _collect_evidence_integrity_audit(conn)
    finally:
        conn.close()

    payload["available"] = audit["available"]
    payload["total_claim_count"] = audit["total_claim_count"]
    payload["empty_evidence_ids_count"] = audit["empty_evidence_ids_count"]
    payload["empty_evidence_ids_samples"] = audit["empty_evidence_ids_samples"]
    payload["dangling_reference_count"] = audit["dangling_reference_count"]
    payload["dangling_reference_claim_count"] = audit["dangling_reference_claim_count"]
    payload["dangling_reference_samples"] = audit["dangling_reference_samples"]
    payload["deleted_reference_count"] = audit["deleted_reference_count"]
    payload["deleted_reference_claim_count"] = audit["deleted_reference_claim_count"]
    payload["deleted_reference_samples"] = audit["deleted_reference_samples"]
    payload["has_integrity_issues"] = audit["has_integrity_issues"]

    if audit["empty_evidence_ids_count"] > 0:
        payload["warnings"].append(
            f"claims with empty evidence_ids: {audit['empty_evidence_ids_count']}"
        )
    if audit["dangling_reference_count"] > 0:
        payload["warnings"].append(
            f"claims reference missing evidence rows: "
            f"{audit['dangling_reference_count']} dangling references across "
            f"{audit['dangling_reference_claim_count']} claims"
        )
    if audit["deleted_reference_count"] > 0:
        payload["warnings"].append(
            f"claims reference soft-deleted evidence: "
            f"{audit['deleted_reference_count']} deleted references across "
            f"{audit['deleted_reference_claim_count']} claims"
        )

    if strict:
        payload["ok"] = not payload["warnings"]
    else:
        payload["ok"] = True

    return payload


def claim_relations_schema_receipt(
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    status = collect_db_status(db_path=db_path)
    audit = status.get("claim_relations_audit", {})
    schema_version = int(status.get("schema_version") or 0)
    schema_contract_enforced = bool(audit.get("schema_contract_enforced", False))
    verification_state = "not_enforced"
    if not status.get("db_exists", False):
        verification_state = "missing_db"
    elif not audit.get("available", False):
        verification_state = "unavailable"
    elif schema_contract_enforced and schema_version >= 4:
        verification_state = "verified"

    payload: dict[str, Any] = {
        "resolved_db_path": str(status["resolved_db_path"]),
        "canonical_db_path": str(status["canonical_db_path"]),
        "schema_version": status["schema_version"],
        "latest_schema_version": status["latest_schema_version"],
        "migration_key": CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
        "available": bool(audit.get("available", False)),
        "verification_state": verification_state,
        "schema_contract_enforced": schema_contract_enforced,
        "directed_edge_unique_enforced": bool(audit.get("directed_edge_unique_enforced", False)),
        "endpoint_foreign_keys_enforced": bool(audit.get("endpoint_foreign_keys_enforced", False)),
        "unique_index_names": list(audit.get("unique_index_names", [])),
        "foreign_key_targets": list(audit.get("foreign_key_targets", [])),
    }
    if "cli_db_path" in status:
        payload["cli_db_path"] = status["cli_db_path"]
    return payload


def preflight_claim_relations_unique_migration(
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    status = collect_db_status(db_path=db_path)
    tables = status.get("tables", {})
    counts = status.get("counts", {})
    audit = status.get("claim_relations_audit", {})

    missing_required_tables = [
        table_name
        for table_name in ("claim", "claim_relations")
        if not tables.get(table_name, False)
    ]
    duplicate_group_count = int(audit.get("duplicate_directed_edge_group_count", 0) or 0)
    duplicate_row_count = int(audit.get("duplicate_directed_edge_row_count", 0) or 0)
    orphan_relation_count = int(audit.get("orphan_relation_count", 0) or 0)
    orphan_endpoint_count = int(audit.get("orphan_endpoint_count", 0) or 0)
    schema_contract_enforced = bool(audit.get("schema_contract_enforced", False))
    already_applied = bool(schema_contract_enforced and int(status.get("schema_version") or 0) >= 4)

    blocking_reasons: list[str] = []
    if not status["db_exists"]:
        blocking_reasons.append("resolved database does not exist yet")
    if missing_required_tables:
        blocking_reasons.append("required tables missing: " + ", ".join(missing_required_tables))
    resolved_db_path = str(status["resolved_db_path"])
    canonical_path = str(status["canonical_db_path"])
    resolved_db_is_canonical = resolved_db_path == canonical_path
    if not resolved_db_is_canonical:
        blocking_reasons.append(
            "explicit claim_relations unique migration is only allowed on canonical_db_path"
        )
    if duplicate_group_count > 0:
        blocking_reasons.append("duplicate directed edges must be cleared before unique migration")
    if orphan_endpoint_count > 0:
        blocking_reasons.append(
            "orphan claim relation endpoints must be cleared before unique migration"
        )

    has_relevant_tables = any(
        tables.get(table_name, False) for table_name in ("claim", "claim_relations")
    )
    ready = not blocking_reasons and not already_applied
    migration_state = "blocked"
    if not blocking_reasons and already_applied:
        migration_state = "already_applied"
    elif ready:
        migration_state = "ready"
    recommended_steps = [
        "confirm the target DB is canonical_db_path",
        "create a fresh backup with `uv run openeternal db backup` before any real migration",
        (
            "optionally run `uv run openeternal db doctor --json --strict` on the "
            "canonical DB for broader audit visibility; explicit migration still "
            "gates on preflight readiness"
        ),
        "run `uv run openeternal db preflight-claim-relations-unique"
        " --json --strict` until blocking_reasons is empty",
        "execute `uv run openeternal db migrate"
        " --claim-relations-unique` as the separate explicit"
        " DDL step; this preflight never mutates schema or data",
    ]
    if not resolved_db_is_canonical and not already_applied:
        recommended_steps = [
            "switch to canonical_db_path before treating this target as ready_for_unique_migration",
            *recommended_steps,
        ]
    if already_applied and resolved_db_is_canonical:
        recommended_steps = [
            "confirm the target DB is canonical_db_path",
            "rerunning `uv run openeternal db migrate"
            " --claim-relations-unique` should remain a no-op"
            " on this canonical DB",
            "use the no-op migrate output post_migration_audit"
            " as the migrated-schema receipt when a fresh"
            " receipt is needed",
            "optionally run `uv run openeternal db doctor"
            " --json --strict` on the canonical DB for broader"
            " audit visibility; doctor strict is not the"
            " migrated-schema verifier and may fail on"
            " unrelated warnings",
            "no explicit UNIQUE/FK migration is required;"
            " claim_relations already enforces the migrated"
            " schema contract",
        ]
    elif already_applied and not resolved_db_is_canonical:
        recommended_steps = [
            "do not treat this non-canonical target as an"
            " explicit migration success path, even though"
            " the migrated schema contract is already present",
            "switch to canonical_db_path before treating"
            " this target as migration_state=already_applied",
            "rerun `uv run openeternal db"
            " preflight-claim-relations-unique --json --strict`"
            " on the canonical DB before any explicit"
            " migration decision",
            "use `uv run openeternal db migrate"
            " --claim-relations-unique` on the canonical DB"
            " for a no-op post_migration_audit receipt if"
            " already_applied persists",
            "optionally run `uv run openeternal db doctor"
            " --json --strict` on the canonical DB for broader"
            " audit visibility; doctor strict is not the"
            " migrated-schema verifier and may fail on"
            " unrelated warnings",
        ]
    payload: dict[str, Any] = {
        "ok": not blocking_reasons,
        "db_exists": status["db_exists"],
        "resolved_db_path": resolved_db_path,
        "canonical_db_path": canonical_path,
        "resolved_db_is_canonical": resolved_db_is_canonical,
        "schema_version": status["schema_version"],
        "latest_schema_version": status["latest_schema_version"],
        "migration_state": migration_state,
        "already_applied": already_applied,
        "schema_contract_enforced": schema_contract_enforced,
        "missing_required_tables": missing_required_tables,
        "claim_relations_row_count": int(counts.get("claim_relations") or 0),
        "unique_index_names": list(audit.get("unique_index_names", [])),
        "foreign_key_targets": list(audit.get("foreign_key_targets", [])),
        "directed_edge_unique_enforced": bool(audit.get("directed_edge_unique_enforced", False)),
        "endpoint_foreign_keys_enforced": bool(audit.get("endpoint_foreign_keys_enforced", False)),
        "duplicate_directed_edge_group_count": duplicate_group_count,
        "duplicate_directed_edge_row_count": duplicate_row_count,
        "duplicate_directed_edge_samples": list(audit.get("duplicate_directed_edge_samples", [])),
        "orphan_relation_count": orphan_relation_count,
        "orphan_endpoint_count": orphan_endpoint_count,
        "orphan_relation_samples": list(audit.get("orphan_relation_samples", [])),
        "ready_for_unique_migration": ready,
        "requires_backup": bool(
            status["db_exists"]
            and resolved_db_is_canonical
            and has_relevant_tables
            and not already_applied
        ),
        "audit_target_has_relevant_tables": has_relevant_tables,
        "blocking_reasons": blocking_reasons,
        "explicit_execution": {
            "required": True,
            "migration_key": CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY,
            "command_flag": "--claim-relations-unique",
            "migration_registered": explicit_migration_registered(
                CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
            ),
            "already_applied": already_applied,
            "execution_required": not already_applied,
        },
        "mutation_boundary": {
            "preflight_is_read_only": True,
            "real_migration_executed": False,
            "data_cleanup_executed": False,
            "allowed_mutating_preparation_commands": [
                "uv run openeternal db backup",
            ],
        },
        "recommended_steps": recommended_steps,
    }
    if "cli_db_path" in status:
        payload["cli_db_path"] = status["cli_db_path"]
    return payload


def backup_database(*, db_path: str | None = None, out_path: Path | None = None) -> dict[str, Any]:
    source_db = get_sqlite_db_path(db_path, create_parent=False)
    if not source_db.exists():
        raise FileNotFoundError(f"database not found: {source_db}")

    if out_path is None:
        backup_dir = get_exports_dir() / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = (backup_dir / f"{source_db.stem}-{timestamp}.db").resolve()
    else:
        destination = out_path.expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)

    if destination == source_db:
        raise ValueError("backup destination must differ from source database")

    src_conn = sqlite3.connect(source_db)
    dst_conn = sqlite3.connect(destination)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        src_conn.close()
        dst_conn.close()

    return {
        "source_db": str(source_db),
        "backup_path": str(destination),
        "bytes": destination.stat().st_size,
    }


def is_owned_auto_backup(path: Path, *, source_db: Path) -> bool:
    """Return whether *path* matches this database's generated auto-backup contract."""

    pattern = re.compile(
        rf"^{re.escape(source_db.stem)}-\d{{8}}T\d{{6}}Z\.db$",
        re.IGNORECASE,
    )
    return path.suffix.lower() == ".db" and pattern.fullmatch(path.name) is not None


def restore_database(*, source_backup: Path, db_path: str | None = None) -> dict[str, Any]:
    from openeternal.infrastructure.db.connection import reset_db_runtime

    backup_path = source_backup.expanduser().resolve()
    if not backup_path.exists():
        raise FileNotFoundError(f"backup database not found: {backup_path}")

    target_db = get_sqlite_db_path(db_path)
    if backup_path == target_db:
        raise ValueError("backup source must differ from restore target database")

    target_db.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    staging_db = target_db.parent / f".{target_db.name}.restore-{timestamp}.tmp"
    safety_backup_path: Path | None = None
    src_conn = sqlite3.connect(backup_path)
    staging_conn = sqlite3.connect(staging_db)
    try:
        src_conn.backup(staging_conn)
        staging_conn.commit()
        quick_check = staging_conn.execute("PRAGMA quick_check").fetchone()
        if quick_check is None or quick_check[0] != "ok":
            raise ValueError(f"backup database failed integrity check: {quick_check}")
        if staging_conn.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("backup database contains foreign-key violations")
    finally:
        src_conn.close()
        staging_conn.close()

    try:
        if target_db.exists():
            reset_db_runtime(str(target_db))
            checkpoint_conn = sqlite3.connect(target_db)
            try:
                checkpoint_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            finally:
                checkpoint_conn.close()

            default_target = get_sqlite_db_path(None).resolve()
            safety_dir = (
                get_exports_dir() / "backups"
                if target_db == default_target
                else target_db.parent / "backups"
            )
            safety_backup_path = safety_dir / f"{target_db.stem}-pre-restore-{timestamp}.db"
            backup_database(db_path=str(target_db), out_path=safety_backup_path)

        reset_db_runtime(str(target_db))
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{target_db}{suffix}")
            if sidecar.exists():
                sidecar.unlink()
        os.replace(staging_db, target_db)
    finally:
        if staging_db.exists():
            staging_db.unlink()
        reset_db_runtime(str(target_db))

    return {
        "backup_path": str(backup_path),
        "restored_db": str(target_db),
        "bytes": target_db.stat().st_size,
        "safety_backup_path": (
            str(safety_backup_path) if safety_backup_path is not None else None
        ),
    }


def import_legacy_database(*, source_db: Path, target_db: Path) -> dict[str, Any]:
    from openeternal.infrastructure.db.connection import reset_db_runtime

    if not source_db.exists():
        raise FileNotFoundError(f"legacy database not found: {source_db}")
    if source_db.resolve() == target_db.resolve():
        raise ValueError("source and target database paths must differ")

    tables_to_copy = ("evidence", "claim", "claim_relations", "conflict_audit")
    copied: dict[str, dict[str, int]] = {}
    reset_db_runtime(str(target_db))

    src_conn = sqlite3.connect(source_db)
    dst_conn = sqlite3.connect(target_db)
    try:
        for table_name in tables_to_copy:
            _validate_sql_identifier(table_name, label="table_name")
            if not _table_exists(src_conn, table_name) or not _table_exists(dst_conn, table_name):
                continue

            src_columns = [row[1] for row in src_conn.execute(f"PRAGMA table_info({table_name})")]
            dst_columns = [row[1] for row in dst_conn.execute(f"PRAGMA table_info({table_name})")]
            for col in src_columns:
                _validate_sql_identifier(col, label="column_name")
            columns = [column for column in src_columns if column in dst_columns]
            if not columns:
                continue

            column_list = ", ".join(columns)
            placeholders = ", ".join("?" for _ in columns)
            rows = list(src_conn.execute(f"SELECT {column_list} FROM {table_name}"))
            before_changes = dst_conn.total_changes
            dst_conn.executemany(
                f"INSERT OR IGNORE INTO {table_name} ({column_list}) VALUES ({placeholders})",
                rows,
            )
            inserted = dst_conn.total_changes - before_changes
            copied[table_name] = {
                "rows_seen": len(rows),
                "rows_inserted": int(inserted),
                "rows_ignored": len(rows) - int(inserted),
            }

        dst_conn.commit()
    finally:
        src_conn.close()
        dst_conn.close()
        reset_db_runtime(str(target_db))

    return {
        "source_db": str(source_db),
        "target_db": str(target_db),
        "copied_tables": copied,
    }
