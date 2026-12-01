from __future__ import annotations

from pathlib import Path

from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.diagnostics import (
    claim_relations_schema_receipt,
    doctor_database,
    doctor_evidence_integrity,
    preflight_claim_relations_unique_migration,
)
from openeternal.infrastructure.db.identity_store import DEFAULT_USER_ID, IdentityStore
from openeternal.infrastructure.db.migrations import CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
from openeternal.infrastructure.db.models import (
    ClaimORM,
    ClaimRelationORM,
    EvidenceORM,
    PersonAliasORM,
    PersonORM,
    PlatformIdentityORM,
    UserORM,
)
from openeternal.utils.time import utc_now_iso


def test_db_doctor_reports_identity_audit_for_baseline_self_identity(tmp_path) -> None:
    db_path = tmp_path / "diagnostics.db"

    session = open_session(str(db_path))
    try:
        IdentityStore(session).set_self_identity(
            platform="wechat",
            platform_user_id="wxid_me",
            display_name="Me",
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_database(db_path=str(db_path))
    identity_audit = payload["identity_audit"]

    assert identity_audit["available"] is True
    assert identity_audit["user_count"] == 1
    assert identity_audit["person_count"] == 1
    assert identity_audit["platform_identity_count"] == 1
    assert identity_audit["self_identity_count"] == 1
    assert identity_audit["self_identity_platform_counts"] == {"wechat": 1}
    assert identity_audit["alias_collision_count"] == 0
    assert identity_audit["self_identity_mismatch_count"] == 0
    assert payload["claim_relations_audit"]["available"] is True
    assert payload["claim_relations_audit"]["schema_contract_enforced"] is False
    assert payload["claim_relations_audit"]["duplicate_directed_edge_group_count"] == 0
    assert payload["claim_relations_audit"]["orphan_endpoint_count"] == 0
    assert (
        "person_alias contains ambiguous alias collisions across multiple persons"
        not in payload["warnings"]
    )


def test_db_doctor_warns_on_identity_drift_and_alias_collisions(tmp_path) -> None:
    db_path = tmp_path / "diagnostics.db"

    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                PersonORM(id="person:self", display_name="Me", created_at=utc_now_iso()),
                PersonORM(id="person:other", display_name="Other", created_at=utc_now_iso()),
                UserORM(
                    id=DEFAULT_USER_ID,
                    default_person_id="person:self",
                    created_at=utc_now_iso(),
                ),
                PlatformIdentityORM(
                    id="platform_identity:self-1",
                    person_id="person:self",
                    platform="wechat",
                    platform_user_id="wxid_me",
                    is_self=True,
                    created_at=utc_now_iso(),
                ),
                PlatformIdentityORM(
                    id="platform_identity:self-2",
                    person_id="person:other",
                    platform="wechat",
                    platform_user_id="wxid_other",
                    is_self=True,
                    created_at=utc_now_iso(),
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                PersonAliasORM(person_id="person:self", alias="same-alias"),
                PersonAliasORM(person_id="person:other", alias="same-alias"),
            ]
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_database(db_path=str(db_path))
    identity_audit = payload["identity_audit"]

    assert payload["ok"] is False
    assert identity_audit["self_identity_platform_counts"] == {"wechat": 2}
    assert identity_audit["self_identity_mismatch_count"] == 1
    assert identity_audit["alias_collision_count"] == 1
    assert identity_audit["alias_collision_samples"] == [
        {
            "alias": "same-alias",
            "person_count": 2,
            "person_ids": ["person:other", "person:self"],
        }
    ]
    assert "multiple self platform identities exist for platform=wechat" in payload["warnings"]
    assert (
        "self platform identities are not anchored to any user.default_person_id"
        in payload["warnings"]
    )
    assert (
        "person_alias contains ambiguous alias collisions across multiple persons"
        in payload["warnings"]
    )


def test_claim_relations_unique_migration_preflight_blocks_clean_non_canonical_db(tmp_path) -> None:
    db_path = tmp_path / "diagnostics.db"

    session = open_session(str(db_path))
    session.close()

    payload = preflight_claim_relations_unique_migration(db_path=str(db_path))

    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is False
    assert payload["schema_contract_enforced"] is False
    assert payload["ready_for_unique_migration"] is False
    assert payload["requires_backup"] is False
    assert payload["audit_target_has_relevant_tables"] is True
    assert Path(payload["canonical_db_path"]) != db_path.resolve()
    assert payload["resolved_db_is_canonical"] is False
    assert payload["missing_required_tables"] == []
    assert payload["claim_relations_row_count"] == 0
    assert payload["duplicate_directed_edge_group_count"] == 0
    assert payload["orphan_endpoint_count"] == 0
    assert payload["blocking_reasons"] == [
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
    ]
    assert payload["explicit_execution"] == {
        "required": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "already_applied": False,
        "execution_required": True,
    }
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


def test_db_doctor_reports_claim_relation_duplicates_and_orphans(tmp_path) -> None:
    db_path = tmp_path / "diagnostics.db"
    timestamp = utc_now_iso()

    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim:source",
                    claim_type="fact",
                    entity_key="person:alice",
                    content="Alice works at Example",
                    confidence=0.9,
                    evidence_ids="[]",
                    created_at=timestamp,
                ),
                ClaimORM(
                    id="claim:target",
                    claim_type="fact",
                    entity_key="company:example",
                    content="Example employs Alice",
                    confidence=0.8,
                    evidence_ids="[]",
                    created_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:dup-1",
                    source_claim_id="claim:source",
                    target_claim_id="claim:target",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:dup-2",
                    source_claim_id="claim:source",
                    target_claim_id="claim:target",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:orphan",
                    source_claim_id="claim:source",
                    target_claim_id="claim:missing",
                    relation_type="IMPLIES",
                    confidence=0.6,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_database(db_path=str(db_path))
    audit = payload["claim_relations_audit"]

    assert payload["ok"] is False
    assert audit["available"] is True
    assert audit["schema_contract_enforced"] is False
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
    assert audit["has_integrity_issues"] is True
    assert (
        "claim_relations contains duplicate directed edges for the same "
        "source_claim_id/target_claim_id/relation_type"
    ) in payload["warnings"]
    assert (
        "claim_relations references missing claim rows via source_claim_id/target_claim_id"
    ) in payload["warnings"]


def test_claim_relations_unique_migration_preflight_blocks_on_duplicates_and_orphans(
    tmp_path,
) -> None:
    db_path = tmp_path / "diagnostics.db"
    timestamp = utc_now_iso()

    session = open_session(str(db_path))
    try:
        session.add_all(
            [
                ClaimORM(
                    id="claim:source",
                    claim_type="fact",
                    entity_key="person:alice",
                    content="Alice works at Example",
                    confidence=0.9,
                    evidence_ids="[]",
                    created_at=timestamp,
                ),
                ClaimORM(
                    id="claim:target",
                    claim_type="fact",
                    entity_key="company:example",
                    content="Example employs Alice",
                    confidence=0.8,
                    evidence_ids="[]",
                    created_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:dup-1",
                    source_claim_id="claim:source",
                    target_claim_id="claim:target",
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:dup-2",
                    source_claim_id="claim:source",
                    target_claim_id="claim:target",
                    relation_type="RELATED_TO",
                    confidence=0.7,
                    evidence_ids="[]",
                    inferred_by="llm",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
                ClaimRelationORM(
                    id="rel:orphan",
                    source_claim_id="claim:source",
                    target_claim_id="claim:missing",
                    relation_type="IMPLIES",
                    confidence=0.6,
                    evidence_ids="[]",
                    inferred_by="system",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    payload = preflight_claim_relations_unique_migration(db_path=str(db_path))

    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is False
    assert payload["schema_contract_enforced"] is False
    assert payload["ready_for_unique_migration"] is False
    assert payload["requires_backup"] is False
    assert payload["audit_target_has_relevant_tables"] is True
    assert Path(payload["canonical_db_path"]) != db_path.resolve()
    assert payload["resolved_db_is_canonical"] is False
    assert payload["claim_relations_row_count"] == 3
    assert payload["duplicate_directed_edge_group_count"] == 1
    assert payload["duplicate_directed_edge_row_count"] == 2
    assert payload["duplicate_directed_edge_samples"] == [
        {
            "source_claim_id": "claim:source",
            "target_claim_id": "claim:target",
            "relation_type": "RELATED_TO",
            "row_count": 2,
            "relation_ids": ["rel:dup-1", "rel:dup-2"],
        }
    ]
    assert payload["orphan_relation_count"] == 1
    assert payload["orphan_endpoint_count"] == 1
    assert payload["orphan_relation_samples"] == [
        {
            "relation_id": "rel:orphan",
            "source_claim_id": "claim:source",
            "target_claim_id": "claim:missing",
            "relation_type": "IMPLIES",
            "missing_endpoints": ["target"],
        }
    ]
    assert payload["blocking_reasons"] == [
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
        "duplicate directed edges must be cleared before unique migration",
        "orphan claim relation endpoints must be cleared before unique migration",
    ]
    assert payload["explicit_execution"] == {
        "required": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "already_applied": False,
        "execution_required": True,
    }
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


def test_db_doctor_reports_claim_relations_schema_contract_after_explicit_migration(
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "diagnostics-migrated.db").resolve())
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    payload = doctor_database(db_path=db_path)
    audit = payload["claim_relations_audit"]

    assert audit["schema_contract_enforced"] is True
    assert audit["directed_edge_unique_enforced"] is True
    assert audit["endpoint_foreign_keys_enforced"] is True
    assert audit["unique_index_names"] == ["uq_claim_relations_directed_edge"]
    assert audit["foreign_key_targets"] == [
        {"from": "target_claim_id", "table": "claim"},
        {"from": "source_claim_id", "table": "claim"},
    ]
    assert (
        "claim_relations schema_version indicates UNIQUE/FK migration should be applied, "
        "but the enforced schema contract is not visible"
    ) not in payload["warnings"]


def test_claim_relations_schema_receipt_reports_verified_after_explicit_migration(
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "diagnostics-migrated.db").resolve())
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    payload = claim_relations_schema_receipt(db_path=db_path)

    assert payload["migration_key"] == "claim_relations_unique"
    assert payload["verification_state"] == "verified"
    assert payload["schema_contract_enforced"] is True
    assert payload["directed_edge_unique_enforced"] is True
    assert payload["endpoint_foreign_keys_enforced"] is True
    assert payload["unique_index_names"] == ["uq_claim_relations_directed_edge"]
    assert payload["foreign_key_targets"] == [
        {"from": "target_claim_id", "table": "claim"},
        {"from": "source_claim_id", "table": "claim"},
    ]


def test_claim_relations_unique_migration_preflight_reports_already_applied_after_explicit_migration(
    monkeypatch,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / ".openeternal"
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(data_dir / "db" / "openeternal.db"))
    db_path = str((data_dir / "db" / "openeternal.db").resolve())
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    payload = preflight_claim_relations_unique_migration(db_path=db_path)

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


def test_claim_relations_unique_migration_preflight_blocks_non_canonical_already_applied_db(
    tmp_path: Path,
) -> None:
    db_path = str((tmp_path / "diagnostics-migrated-noncanonical.db").resolve())
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )

    payload = preflight_claim_relations_unique_migration(db_path=db_path)

    assert payload["ok"] is False
    assert payload["migration_state"] == "blocked"
    assert payload["already_applied"] is True
    assert payload["schema_contract_enforced"] is True
    assert payload["ready_for_unique_migration"] is False
    assert payload["requires_backup"] is False
    assert payload["audit_target_has_relevant_tables"] is True
    assert Path(payload["canonical_db_path"]) != Path(db_path)
    assert payload["resolved_db_is_canonical"] is False
    assert payload["blocking_reasons"] == [
        "explicit claim_relations unique migration is only allowed on canonical_db_path",
    ]
    assert payload["explicit_execution"] == {
        "required": True,
        "migration_key": "claim_relations_unique",
        "command_flag": "--claim-relations-unique",
        "migration_registered": True,
        "already_applied": True,
        "execution_required": False,
    }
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


def _create_evidence(session, evidence_id: str, *, deleted: bool = False) -> None:
    """Insert a minimal evidence row for testing."""
    session.add(
        EvidenceORM(
            id=evidence_id,
            content=f"content for {evidence_id}",
            source=f"test:{evidence_id}",
            captured_at=utc_now_iso(),
            ingested_at=None,
            type="text",
            metadata_json="{}",
            is_deleted=deleted,
            deleted_at=utc_now_iso() if deleted else None,
        )
    )


def test_doctor_evidence_integrity_clean_db(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        _create_evidence(session, "ev:2")
        session.add(
            ClaimORM(
                id="claim:1",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice works at Example",
                confidence=0.9,
                evidence_ids='["ev:1", "ev:2"]',
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_evidence_integrity(db_path=db_path)

    assert payload["ok"] is True
    assert payload["strict"] is False
    assert payload["db_exists"] is True
    assert payload["available"] is True
    assert payload["total_claim_count"] == 1
    assert payload["empty_evidence_ids_count"] == 0
    assert payload["dangling_reference_count"] == 0
    assert payload["deleted_reference_count"] == 0
    assert payload["has_integrity_issues"] is False
    assert payload["warnings"] == []


def test_doctor_evidence_integrity_empty_evidence_ids(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        session.add_all(
            [
                ClaimORM(
                    id="claim:empty-list",
                    claim_type="fact",
                    entity_key="person:alice",
                    content="Alice likes tea",
                    confidence=0.8,
                    evidence_ids="[]",
                    created_at=utc_now_iso(),
                ),
                ClaimORM(
                    id="claim:empty-string",
                    claim_type="fact",
                    entity_key="person:bob",
                    content="Bob likes coffee",
                    confidence=0.7,
                    evidence_ids="",
                    created_at=utc_now_iso(),
                ),
                ClaimORM(
                    id="claim:null",
                    claim_type="fact",
                    entity_key="person:carol",
                    content="Carol likes juice",
                    confidence=0.6,
                    evidence_ids="null",
                    created_at=utc_now_iso(),
                ),
                ClaimORM(
                    id="claim:valid",
                    claim_type="fact",
                    entity_key="person:dave",
                    content="Dave likes water",
                    confidence=0.9,
                    evidence_ids='["ev:1"]',
                    created_at=utc_now_iso(),
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_evidence_integrity(db_path=db_path, strict=True)

    assert payload["ok"] is False
    assert payload["total_claim_count"] == 4
    assert payload["empty_evidence_ids_count"] == 3
    assert sorted(payload["empty_evidence_ids_samples"]) == [
        "claim:empty-list",
        "claim:empty-string",
        "claim:null",
    ]
    assert payload["has_integrity_issues"] is True
    assert any("empty evidence_ids" in w for w in payload["warnings"])


def test_doctor_evidence_integrity_dangling_references(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        session.add(
            ClaimORM(
                id="claim:dangling",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice visited nonexistent places",
                confidence=0.8,
                evidence_ids='["ev:1", "ev:nonexistent"]',
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_evidence_integrity(db_path=db_path, strict=True)

    assert payload["ok"] is False
    assert payload["dangling_reference_count"] == 1
    assert payload["dangling_reference_claim_count"] == 1
    assert payload["dangling_reference_samples"] == [
        {
            "claim_id": "claim:dangling",
            "missing_evidence_ids": ["ev:nonexistent"],
        }
    ]
    assert payload["has_integrity_issues"] is True
    assert any("dangling" in w for w in payload["warnings"])


def test_doctor_evidence_integrity_deleted_references(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:active")
        _create_evidence(session, "ev:deleted", deleted=True)
        session.add(
            ClaimORM(
                id="claim:refs-deleted",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice references deleted evidence",
                confidence=0.8,
                evidence_ids='["ev:active", "ev:deleted"]',
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_evidence_integrity(db_path=db_path, strict=True)

    assert payload["ok"] is False
    assert payload["deleted_reference_count"] == 1
    assert payload["deleted_reference_claim_count"] == 1
    assert payload["deleted_reference_samples"] == [
        {
            "claim_id": "claim:refs-deleted",
            "deleted_evidence_ids": ["ev:deleted"],
        }
    ]
    assert payload["has_integrity_issues"] is True
    assert any("deleted evidence" in w for w in payload["warnings"])


def test_doctor_evidence_integrity_strict_mode_clean(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        session.add(
            ClaimORM(
                id="claim:ok",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice is fine",
                confidence=0.9,
                evidence_ids='["ev:1"]',
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    # strict=True with no issues -> ok is True
    payload_strict = doctor_evidence_integrity(db_path=db_path, strict=True)
    assert payload_strict["ok"] is True
    assert payload_strict["strict"] is True
    assert payload_strict["warnings"] == []

    # strict=False with no issues -> ok is True
    payload_normal = doctor_evidence_integrity(db_path=db_path, strict=False)
    assert payload_normal["ok"] is True
    assert payload_normal["strict"] is False


def test_doctor_evidence_integrity_strict_mode_with_issues(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        session.add(
            ClaimORM(
                id="claim:empty",
                claim_type="fact",
                entity_key="person:alice",
                content="Alice has no evidence",
                confidence=0.5,
                evidence_ids="[]",
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    # strict=True with issues -> ok is False
    payload_strict = doctor_evidence_integrity(db_path=db_path, strict=True)
    assert payload_strict["ok"] is False
    assert payload_strict["strict"] is True
    assert payload_strict["empty_evidence_ids_count"] == 1
    assert len(payload_strict["warnings"]) > 0

    # strict=False with issues -> ok is True (issues reported but not blocking)
    payload_normal = doctor_evidence_integrity(db_path=db_path, strict=False)
    assert payload_normal["ok"] is True
    assert payload_normal["strict"] is False
    assert payload_normal["empty_evidence_ids_count"] == 1
    assert len(payload_normal["warnings"]) > 0


def test_doctor_evidence_integrity_report_schema_completeness(tmp_path) -> None:
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        session.add(
            ClaimORM(
                id="claim:1",
                claim_type="fact",
                entity_key="person:alice",
                content="Test",
                confidence=0.9,
                evidence_ids='["ev:1"]',
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_evidence_integrity(db_path=db_path)

    expected_keys = {
        "ok",
        "strict",
        "resolved_db_path",
        "db_exists",
        "available",
        "total_claim_count",
        "empty_evidence_ids_count",
        "empty_evidence_ids_samples",
        "dangling_reference_count",
        "dangling_reference_claim_count",
        "dangling_reference_samples",
        "deleted_reference_count",
        "deleted_reference_claim_count",
        "deleted_reference_samples",
        "has_integrity_issues",
        "warnings",
    }
    assert expected_keys == set(payload.keys())
    # All sample/list fields should be lists
    assert isinstance(payload["empty_evidence_ids_samples"], list)
    assert isinstance(payload["dangling_reference_samples"], list)
    assert isinstance(payload["deleted_reference_samples"], list)
    assert isinstance(payload["warnings"], list)


def test_doctor_evidence_integrity_missing_database(tmp_path) -> None:
    db_path = str(tmp_path / "nonexistent.db")

    payload = doctor_evidence_integrity(db_path=db_path, strict=True)

    assert payload["ok"] is False
    assert payload["db_exists"] is False
    assert payload["available"] is False
    assert any("does not exist" in w for w in payload["warnings"])


def test_collect_evidence_integrity_in_doctor_database(tmp_path) -> None:
    """Verify that doctor_database includes evidence_integrity_audit."""
    db_path = str(tmp_path / "diagnostics.db")

    session = open_session(db_path)
    try:
        _create_evidence(session, "ev:1")
        session.add(
            ClaimORM(
                id="claim:empty",
                claim_type="fact",
                entity_key="person:alice",
                content="No evidence",
                confidence=0.5,
                evidence_ids="[]",
                created_at=utc_now_iso(),
            )
        )
        session.commit()
    finally:
        session.close()

    payload = doctor_database(db_path=db_path)

    assert "evidence_integrity_audit" in payload
    audit = payload["evidence_integrity_audit"]
    assert audit["available"] is True
    assert audit["empty_evidence_ids_count"] == 1
    assert audit["has_integrity_issues"] is True
    assert payload["ok"] is False
    assert any("empty evidence_ids" in w for w in payload["warnings"])
