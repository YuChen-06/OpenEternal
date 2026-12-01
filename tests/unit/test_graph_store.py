"""Unit tests for GraphStore"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.graph_store import (
    ClaimRelationWriteRejected,
    GraphStore,
    RelationType,
)
from openeternal.infrastructure.db.migrations import CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY
from openeternal.infrastructure.db.models import Base, ClaimORM, ClaimRelationORM


@pytest.fixture
def session():
    """In-memory SQLite session for tests"""
    engine = create_engine("sqlite:///:memory:", echo=False, future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    sess = session_factory()
    yield sess
    sess.close()


@pytest.fixture
def graph_store(session: Session) -> GraphStore:
    for claim_id in ("claim-a", "claim-b", "claim-c", "claim-d"):
        session.merge(
            ClaimORM(
                id=claim_id,
                claim_type="preference",
                entity_key=f"person:{claim_id}",
                content=f"seed {claim_id}",
                confidence=0.9,
                evidence_ids='["ev-001"]',
                state="active",
                created_at="2026-03-19T12:00:00Z",
                metadata_json="{}",
                memory_level="working",
            )
        )
    session.commit()
    return GraphStore(session)


def _seed_claim(
    session: Session,
    claim_id: str,
    *,
    content: str,
    entity_key: str = "person:test",
) -> None:
    session.merge(
        ClaimORM(
            id=claim_id,
            claim_type="preference",
            entity_key=entity_key,
            content=content,
            confidence=0.9,
            evidence_ids='["ev-001"]',
            state="active",
            created_at="2026-03-19T12:00:00Z",
            metadata_json="{}",
            memory_level="working",
        )
    )
    session.commit()


def _prepare_migrated_graph_db(db_path: str) -> None:
    reset_db_runtime(db_path)
    prepare_database(
        db_path,
        include_explicit={CLAIM_RELATIONS_UNIQUE_MIGRATION_KEY},
    )


def _seed_claims_in_db(db_path: str, *claim_ids: str) -> None:
    session = open_session(db_path)
    try:
        for claim_id in claim_ids:
            session.merge(
                ClaimORM(
                    id=claim_id,
                    claim_type="preference",
                    entity_key=f"person:{claim_id}",
                    content=f"seed {claim_id}",
                    confidence=0.9,
                    evidence_ids='["ev-001"]',
                    state="active",
                    created_at="2026-03-19T12:00:00Z",
                    metadata_json="{}",
                    memory_level="working",
                )
            )
        session.commit()
    finally:
        session.close()


class TestGraphStore:
    def test_add_relation_success(self, graph_store: GraphStore) -> None:
        """Test adding a basic IMPLIES relation"""
        result = graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert result is not None
        assert result.created is True
        assert result.updated is False
        assert result.relation.id == "rel-001"

    def test_add_relation_invalid_type(self, graph_store: GraphStore) -> None:
        """Test adding relation with invalid type returns False"""
        result = graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type="INVALID_TYPE",
            confidence=0.8,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "invalid_relation_type"

    def test_add_relation_idempotent_update(self, graph_store: GraphStore) -> None:
        """Test adding same relation twice updates instead of duplicate"""
        # First add
        first_result = graph_store.add_relation(
            relation_id="rel-003",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.5,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None
        assert first_result.created is True

        # Second add with same source/target/type - should update
        result = graph_store.add_relation(
            relation_id="rel-003-updated",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.9,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-003"

        # Should still be only one relation
        neighbors = graph_store.get_neighbors("claim-a", direction="out")
        assert len(neighbors) == 1
        assert neighbors[0].confidence == 0.9

    def test_add_relation_idempotent_update_merges_evidence_ids(
        self, graph_store: GraphStore
    ) -> None:
        first_result = graph_store.add_relation(
            relation_id="rel-merge-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.5,
            evidence_ids=["ev-001", "ev-002"],
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None
        assert first_result.created is True
        assert first_result.relation.evidence_ids == ["ev-001", "ev-002"]

        result = graph_store.add_relation(
            relation_id="rel-merge-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.7,
            evidence_ids=["ev-002", "ev-003"],
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-merge-001"
        assert result.relation.evidence_ids == ["ev-001", "ev-002", "ev-003"]

        neighbors = graph_store.get_neighbors("claim-a", direction="out")
        assert len(neighbors) == 1
        assert neighbors[0].evidence_ids == ["ev-001", "ev-002", "ev-003"]

    def test_add_relation_preserves_user_metadata_against_non_user_upsert(
        self,
        graph_store: GraphStore,
    ) -> None:
        first_result = graph_store.add_relation(
            relation_id="rel-user-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.95,
            evidence_ids=["ev-user-001"],
            inferred_by="user",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None
        assert first_result.created is True
        assert first_result.relation.inferred_by == "user"
        assert first_result.relation.confidence == 0.95

        result = graph_store.add_relation(
            relation_id="rel-user-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.76,
            evidence_ids=["ev-rule-001"],
            inferred_by="rule",
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-user-001"
        assert result.relation.inferred_by == "user"
        assert result.relation.confidence == 0.95
        assert result.relation.evidence_ids == ["ev-user-001", "ev-rule-001"]

    def test_add_relation_prevents_non_user_confidence_downgrade(
        self,
        graph_store: GraphStore,
    ) -> None:
        first_result = graph_store.add_relation(
            relation_id="rel-auto-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.88,
            evidence_ids=["ev-llm-001"],
            inferred_by="llm",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None
        assert first_result.created is True
        assert first_result.relation.confidence == 0.88

        result = graph_store.add_relation(
            relation_id="rel-auto-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.76,
            evidence_ids=["ev-rule-001"],
            inferred_by="rule",
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-auto-001"
        assert result.relation.confidence == 0.88
        assert result.relation.inferred_by == "llm"
        assert result.relation.evidence_ids == ["ev-llm-001", "ev-rule-001"]

    def test_add_relation_allows_non_user_confidence_upgrade(
        self,
        graph_store: GraphStore,
    ) -> None:
        first_result = graph_store.add_relation(
            relation_id="rel-auto-up-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.76,
            evidence_ids=["ev-rule-001"],
            inferred_by="rule",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None
        assert first_result.created is True

        result = graph_store.add_relation(
            relation_id="rel-auto-up-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.88,
            evidence_ids=["ev-llm-001"],
            inferred_by="llm",
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.confidence == 0.88
        assert result.relation.inferred_by == "llm"
        assert result.relation.evidence_ids == ["ev-rule-001", "ev-llm-001"]

    def test_add_relation_preserves_non_user_inferred_by_without_confidence_upgrade(
        self,
        graph_store: GraphStore,
    ) -> None:
        first_result = graph_store.add_relation(
            relation_id="rel-auto-tie-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.88,
            evidence_ids=["ev-llm-001"],
            inferred_by="llm",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        assert first_result is not None

        result = graph_store.add_relation(
            relation_id="rel-auto-tie-002",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.88,
            evidence_ids=["ev-rule-001"],
            inferred_by="rule",
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        assert result is not None
        assert result.relation.confidence == 0.88
        assert result.relation.inferred_by == "llm"
        assert result.relation.evidence_ids == ["ev-llm-001", "ev-rule-001"]

    def test_add_relation_rejects_missing_claim_endpoint(
        self,
        graph_store: GraphStore,
    ) -> None:
        result = graph_store.add_relation(
            relation_id="rel-missing-001",
            source_claim_id="claim-a",
            target_claim_id="claim-missing",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.6,
            evidence_ids=["ev-001"],
            inferred_by="user",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "missing_claim_endpoint"
        assert graph_store.get_neighbors("claim-a", direction="out") == []

    def test_add_relation_legacy_drift_returns_rejection_instead_of_none(
        self,
        graph_store: GraphStore,
        monkeypatch,
    ) -> None:
        endpoint_checks = {"count": 0}

        def _raise_integrity_error():
            raise IntegrityError(
                "INSERT INTO claim_relations ...",
                {},
                Exception("legacy drift"),
            )

        def _relation_endpoints_exist(**_: object) -> bool:
            endpoint_checks["count"] += 1
            return endpoint_checks["count"] == 1

        monkeypatch.setattr(graph_store._session, "flush", _raise_integrity_error)
        monkeypatch.setattr(graph_store, "_get_existing_relation", lambda **_: None)
        monkeypatch.setattr(graph_store, "_relation_endpoints_exist", _relation_endpoints_exist)

        result = graph_store.add_relation(
            relation_id="rel-legacy-drift-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.6,
            evidence_ids=["ev-legacy"],
            inferred_by="rule",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "referential_integrity_lost"
        assert endpoint_checks["count"] == 2

    def test_add_relation_migrated_schema_create_skips_eager_pre_reads(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-db-first.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b")

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)

            def _unexpected_pre_read(*args, **kwargs):
                raise AssertionError("migrated-schema create path should be DB-first")

            monkeypatch.setattr(graph_store, "_relation_endpoints_exist", _unexpected_pre_read)
            monkeypatch.setattr(graph_store, "_get_existing_relation", _unexpected_pre_read)

            result = graph_store.add_relation(
                relation_id="rel-db-first-001",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.6,
                evidence_ids=["ev-db-first-001"],
                inferred_by="rule",
                created_at="2026-03-19T12:00:00Z",
                updated_at="2026-03-19T12:00:00Z",
            )

            assert result is not None
            assert result.created is True
            assert result.updated is False
            assert result.relation.id == "rel-db-first-001"
            assert result.relation.evidence_ids == ["ev-db-first-001"]
        finally:
            session.close()

    def test_add_relation_migrated_schema_duplicate_write_uses_noop_merge_without_rollback(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-duplicate-noop.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b")

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)

            def _unexpected_rollback():
                raise AssertionError(
                    "migrated duplicate directed-edge write should not use rollback-based recovery"
                )

            def _unexpected_integrity_classification(*args, **kwargs):
                raise AssertionError(
                    "migrated duplicate directed-edge write should not enter integrity "
                    "error classification"
                )

            monkeypatch.setattr(session, "rollback", _unexpected_rollback)
            monkeypatch.setattr(
                graph_store,
                "_classify_sqlite_integrity_error",
                _unexpected_integrity_classification,
            )

            first_result = graph_store.add_relation(
                relation_id="rel-user-001",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.IMPLIES.value,
                confidence=0.95,
                evidence_ids=["ev-user-001"],
                inferred_by="user",
                created_at="2026-03-19T12:00:00Z",
                updated_at="2026-03-19T12:00:00Z",
            )
            result = graph_store.add_relation(
                relation_id="rel-user-002",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.IMPLIES.value,
                confidence=0.76,
                evidence_ids=["ev-rule-001"],
                inferred_by="rule",
                created_at="2026-03-19T12:01:00Z",
                updated_at="2026-03-19T12:01:00Z",
            )
        finally:
            session.close()

        assert first_result is not None
        assert first_result.created is True
        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-user-001"
        assert result.relation.inferred_by == "user"
        assert result.relation.confidence == 0.95
        assert result.relation.evidence_ids == ["ev-user-001", "ev-rule-001"]

    def test_add_relation_merges_concurrent_same_edge_insert_without_rollback_recovery(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-migrated.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b")

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)
            original_execute = session.execute
            raced = {"done": False}

            def _execute_with_race(*args, **kwargs):
                if not raced["done"]:
                    raced["done"] = True
                    race_session = open_session(db_path)
                    try:
                        race_result = GraphStore(race_session).add_relation(
                            relation_id="rel-race-existing",
                            source_claim_id="claim-a",
                            target_claim_id="claim-b",
                            relation_type=RelationType.RELATED_TO.value,
                            confidence=0.9,
                            evidence_ids=["ev-race"],
                            inferred_by="llm",
                            created_at="2026-03-19T12:00:00Z",
                            updated_at="2026-03-19T12:00:00Z",
                        )
                        assert race_result is not None
                        assert race_result.created is True
                        race_session.commit()
                    finally:
                        race_session.close()
                return original_execute(*args, **kwargs)

            def _unexpected_rollback():
                raise AssertionError(
                    "migrated concurrent duplicate write should not use rollback-based "
                    "unique recovery"
                )

            def _unexpected_integrity_classification(*args, **kwargs):
                raise AssertionError(
                    "migrated concurrent duplicate write should not enter integrity "
                    "error classification"
                )

            monkeypatch.setattr(session, "execute", _execute_with_race)
            monkeypatch.setattr(session, "rollback", _unexpected_rollback)
            monkeypatch.setattr(
                graph_store,
                "_classify_sqlite_integrity_error",
                _unexpected_integrity_classification,
            )

            result = graph_store.add_relation(
                relation_id="rel-main-attempt",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.7,
                evidence_ids=["ev-main"],
                inferred_by="rule",
                created_at="2026-03-19T12:01:00Z",
                updated_at="2026-03-19T12:01:00Z",
            )
            session.commit()
        finally:
            session.close()

        assert result is not None
        assert result.created is False
        assert result.updated is True
        assert result.relation.id == "rel-race-existing"
        assert result.relation.confidence == 0.9
        assert result.relation.inferred_by == "llm"
        assert result.relation.evidence_ids == ["ev-race", "ev-main"]

        verify_session = open_session(db_path, readonly=True)
        try:
            relations = verify_session.query(ClaimRelationORM).all()
        finally:
            verify_session.close()
        assert len(relations) == 1
        assert relations[0].id == "rel-race-existing"
        assert relations[0].confidence == 0.9
        assert relations[0].inferred_by == "llm"
        assert json.loads(relations[0].evidence_ids) == ["ev-race", "ev-main"]

    def test_add_relation_rejects_relation_id_primary_key_conflict_without_recovery_reads(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-primary-key.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b", "claim-c")

        seed_session = open_session(db_path)
        try:
            seed_result = GraphStore(seed_session).add_relation(
                relation_id="rel-shared",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.8,
                evidence_ids=["ev-seed"],
                inferred_by="llm",
                created_at="2026-03-19T12:00:00Z",
                updated_at="2026-03-19T12:00:00Z",
            )
            assert seed_result is not None
            assert seed_result.created is True
            seed_session.commit()
        finally:
            seed_session.close()

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)

            def _unexpected_recovery_read(*args, **kwargs):
                raise AssertionError(
                    "relation_id primary-key conflict should be classified before any "
                    "recovery reads"
                )

            monkeypatch.setattr(graph_store, "_get_existing_relation", _unexpected_recovery_read)
            monkeypatch.setattr(graph_store, "_relation_endpoints_exist", _unexpected_recovery_read)

            result = graph_store.add_relation(
                relation_id="rel-shared",
                source_claim_id="claim-a",
                target_claim_id="claim-c",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.6,
                evidence_ids=["ev-main"],
                inferred_by="rule",
                created_at="2026-03-19T12:01:00Z",
                updated_at="2026-03-19T12:01:00Z",
            )
        finally:
            session.close()

        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "relation_id_conflict"

        verify_session = open_session(db_path, readonly=True)
        try:
            relations = verify_session.query(ClaimRelationORM).all()
        finally:
            verify_session.close()
        assert len(relations) == 1
        assert relations[0].id == "rel-shared"
        assert relations[0].source_claim_id == "claim-a"
        assert relations[0].target_claim_id == "claim-b"
        assert json.loads(relations[0].evidence_ids) == ["ev-seed"]

    def test_add_relation_returns_rejection_when_fk_integrity_breaks_before_commit(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-fk.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b")

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)
            original_execute = session.execute
            raced = {"done": False}

            def _execute_with_endpoint_delete(*args, **kwargs):
                if not raced["done"]:
                    raced["done"] = True
                    race_session = open_session(db_path)
                    try:
                        claim_b = race_session.query(ClaimORM).filter_by(id="claim-b").one()
                        race_session.delete(claim_b)
                        race_session.commit()
                    finally:
                        race_session.close()
                return original_execute(*args, **kwargs)

            monkeypatch.setattr(session, "execute", _execute_with_endpoint_delete)

            result = graph_store.add_relation(
                relation_id="rel-fk-attempt",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.7,
                evidence_ids=["ev-main"],
                inferred_by="rule",
                created_at="2026-03-19T12:01:00Z",
                updated_at="2026-03-19T12:01:00Z",
            )
        finally:
            session.close()

        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "referential_integrity_lost"

    def test_add_relation_classifies_fk_failure_without_recovery_reads(
        self,
        tmp_path,
        monkeypatch,
    ) -> None:
        db_path = str((tmp_path / "graph-fk-classified.db").resolve())
        _prepare_migrated_graph_db(db_path)
        _seed_claims_in_db(db_path, "claim-a", "claim-b")

        session = open_session(db_path)
        try:
            graph_store = GraphStore(session)
            original_execute = session.execute
            raced = {"done": False}

            def _execute_with_endpoint_delete(*args, **kwargs):
                if not raced["done"]:
                    raced["done"] = True
                    race_session = open_session(db_path)
                    try:
                        claim_b = race_session.query(ClaimORM).filter_by(id="claim-b").one()
                        race_session.delete(claim_b)
                        race_session.commit()
                    finally:
                        race_session.close()
                return original_execute(*args, **kwargs)

            def _unexpected_recovery_read(*args, **kwargs):
                raise AssertionError(
                    "foreign-key failure should be classified before recovery reads"
                )

            monkeypatch.setattr(session, "execute", _execute_with_endpoint_delete)
            monkeypatch.setattr(graph_store, "_get_existing_relation", _unexpected_recovery_read)
            monkeypatch.setattr(graph_store, "_relation_endpoints_exist", _unexpected_recovery_read)

            result = graph_store.add_relation(
                relation_id="rel-fk-classified-attempt",
                source_claim_id="claim-a",
                target_claim_id="claim-b",
                relation_type=RelationType.RELATED_TO.value,
                confidence=0.7,
                evidence_ids=["ev-main"],
                inferred_by="rule",
                created_at="2026-03-19T12:01:00Z",
                updated_at="2026-03-19T12:01:00Z",
            )
        finally:
            session.close()

        assert isinstance(result, ClaimRelationWriteRejected)
        assert result.reason == "referential_integrity_lost"

    def test_get_neighbors_outgoing(self, graph_store: GraphStore) -> None:
        """Test getting outgoing neighbors"""
        # Setup: A -> B, A -> C
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors("claim-a", direction="out")
        assert len(neighbors) == 2
        target_ids = {n.target_claim_id for n in neighbors}
        assert target_ids == {"claim-b", "claim-c"}

    def test_get_neighbors_incoming(self, graph_store: GraphStore) -> None:
        """Test getting incoming neighbors"""
        # Setup: B -> A, C -> A
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-b",
            target_claim_id="claim-a",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-c",
            target_claim_id="claim-a",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors("claim-a", direction="in")
        assert len(neighbors) == 2
        source_ids = {n.source_claim_id for n in neighbors}
        assert source_ids == {"claim-b", "claim-c"}

    def test_get_neighbors_both_directions(self, graph_store: GraphStore) -> None:
        """Test getting neighbors in both directions"""
        # Setup: A -> B, C -> A
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-c",
            target_claim_id="claim-a",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors("claim-a", direction="both")
        assert len(neighbors) == 2
        relation_map = {n.source_claim_id: n.target_claim_id for n in neighbors}
        assert relation_map == {"claim-a": "claim-b", "claim-c": "claim-a"}

    def test_get_neighbors_filtered_by_type(self, graph_store: GraphStore) -> None:
        """Test filtering neighbors by relation type"""
        # Setup: A -> B (IMPLIES), A -> C (RELATED_TO)
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors(
            "claim-a",
            relation_type=RelationType.IMPLIES.value,
            direction="out",
        )
        assert len(neighbors) == 1
        assert neighbors[0].target_claim_id == "claim-b"

    def test_get_neighbors_respects_depth(self, graph_store: GraphStore) -> None:
        """Test multi-hop traversal expands across additional claim hops."""
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        direct_neighbors = graph_store.get_neighbors("claim-a", direction="out", depth=1)
        assert [neighbor.id for neighbor in direct_neighbors] == ["rel-001"]

        deep_neighbors = graph_store.get_neighbors("claim-a", direction="out", depth=2)
        assert [neighbor.id for neighbor in deep_neighbors] == ["rel-001", "rel-002"]

    def test_detect_conflicts(self, graph_store: GraphStore) -> None:
        """Test detecting CONTRADICTS relations"""
        # Setup: A contradicts B, A implies C
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.9,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        conflicts = graph_store.detect_conflicts("claim-a")
        assert len(conflicts) == 1
        assert conflicts[0].relation_type == RelationType.CONTRADICTS.value
        assert conflicts[0].target_claim_id == "claim-b"

    def test_detect_conflicts_bidirectional(self, graph_store: GraphStore) -> None:
        """Test detecting conflicts in both directions"""
        # Setup: B contradicts A (incoming to A)
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-b",
            target_claim_id="claim-a",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.8,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        conflicts = graph_store.detect_conflicts("claim-a")
        assert len(conflicts) == 1
        assert conflicts[0].source_claim_id == "claim-b"

    def test_self_loop_not_duplicated_in_both(self, graph_store: GraphStore) -> None:
        """Test that self-loop is not duplicated when querying both directions"""
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-a",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors("claim-a", direction="both")
        # Self-loop should appear only once
        assert len(neighbors) == 1
        assert neighbors[0].source_claim_id == "claim-a"
        assert neighbors[0].target_claim_id == "claim-a"

    def test_to_dict_serialization(self, graph_store: GraphStore) -> None:
        """Test ClaimRelation to_dict method"""
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.75,
            evidence_ids=["ev-001", "ev-002"],
            inferred_by="llm",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )

        neighbors = graph_store.get_neighbors("claim-a", direction="out")
        assert len(neighbors) == 1

        d = neighbors[0].to_dict()
        assert d["id"] == "rel-001"
        assert d["source_claim_id"] == "claim-a"
        assert d["target_claim_id"] == "claim-b"
        assert d["relation_type"] == "IMPLIES"
        assert d["confidence"] == 0.75
        assert d["evidence_ids"] == ["ev-001", "ev-002"]
        assert d["inferred_by"] == "llm"

    def test_find_paths_returns_shortest_claim_path(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(session, "claim-b", content="Alice buys beans", entity_key="person:alice")
        _seed_claim(session, "claim-c", content="Alice works remotely", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-001",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-002",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        paths = graph_store.find_paths("claim-a", "claim-c", max_depth=3)

        assert len(paths) == 1
        assert [relation.id for relation in paths[0]] == ["rel-001", "rel-002"]

    def test_explain_paths_returns_hops_and_summary(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(session, "claim-b", content="Alice buys beans", entity_key="person:alice")
        _seed_claim(session, "claim-c", content="Alice works remotely", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-101",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.8,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-102",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.7,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        paths = graph_store.explain_paths("claim-a", "claim-c", max_depth=3)

        assert len(paths) == 1
        assert paths[0]["rank"] == 1
        assert paths[0]["hop_count"] == 2
        assert paths[0]["node_path"] == ["claim-a", "claim-b", "claim-c"]
        assert paths[0]["relation_path"] == ["RELATED_TO", "IMPLIES"]
        assert paths[0]["relation_ids"] == ["rel-101", "rel-102"]
        assert paths[0]["path_confidence"] == 0.7
        assert "claim-a reaches claim-c" in paths[0]["summary"]
        assert paths[0]["steps"][0]["relation"]["id"] == "rel-101"
        assert paths[0]["steps"][1]["relation"]["id"] == "rel-102"
        assert [step["traversal_direction"] for step in paths[0]["steps"]] == [
            "forward",
            "forward",
        ]

    def test_explain_paths_marks_reverse_step_direction(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(session, "claim-b", content="Alice buys beans", entity_key="person:alice")
        _seed_claim(session, "claim-c", content="Alice works remotely", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-121",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.8,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-122",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.7,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        paths = graph_store.explain_paths("claim-c", "claim-a", max_depth=3)

        assert len(paths) == 1
        assert paths[0]["node_path"] == ["claim-c", "claim-b", "claim-a"]
        assert [step["relation"]["id"] for step in paths[0]["steps"]] == ["rel-122", "rel-121"]
        assert [step["traversal_direction"] for step in paths[0]["steps"]] == [
            "reverse",
            "reverse",
        ]

    def test_explain_paths_ranks_shortest_then_strongest_paths(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(session, "claim-b", content="Alice buys beans", entity_key="person:alice")
        _seed_claim(session, "claim-c", content="Alice works remotely", entity_key="person:alice")
        _seed_claim(session, "claim-d", content="Alice avoids commute", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-111",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.7,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-112",
            source_claim_id="claim-b",
            target_claim_id="claim-d",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.6,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-113",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.9,
            created_at="2026-03-19T12:00:30Z",
            updated_at="2026-03-19T12:00:30Z",
        )
        graph_store.add_relation(
            relation_id="rel-114",
            source_claim_id="claim-c",
            target_claim_id="claim-d",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            created_at="2026-03-19T12:01:30Z",
            updated_at="2026-03-19T12:01:30Z",
        )

        paths = graph_store.explain_paths("claim-a", "claim-d", max_depth=3, max_paths=5)

        assert [path["rank"] for path in paths] == [1, 2]
        assert [path["relation_ids"] for path in paths] == [
            ["rel-113", "rel-114"],
            ["rel-111", "rel-112"],
        ]
        assert [path["path_confidence"] for path in paths] == [0.8, 0.6]

    def test_capped_path_results_keep_top_ranked_path_parity(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(session, "claim-b", content="Alice buys beans", entity_key="person:alice")
        _seed_claim(session, "claim-c", content="Alice works remotely", entity_key="person:alice")
        _seed_claim(session, "claim-d", content="Alice avoids commute", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-131",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.7,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-132",
            source_claim_id="claim-b",
            target_claim_id="claim-d",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.6,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-133",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.9,
            created_at="2026-03-19T12:00:30Z",
            updated_at="2026-03-19T12:00:30Z",
        )
        graph_store.add_relation(
            relation_id="rel-134",
            source_claim_id="claim-c",
            target_claim_id="claim-d",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            created_at="2026-03-19T12:01:30Z",
            updated_at="2026-03-19T12:01:30Z",
        )

        ranked_explanations = graph_store.explain_paths(
            "claim-a", "claim-d", max_depth=3, max_paths=5
        )
        capped_explanations = graph_store.explain_paths(
            "claim-a", "claim-d", max_depth=3, max_paths=1
        )
        ranked_paths = graph_store.find_paths("claim-a", "claim-d", max_depth=3, max_paths=5)
        capped_paths = graph_store.find_paths("claim-a", "claim-d", max_depth=3, max_paths=1)

        assert [path["relation_ids"] for path in ranked_explanations] == [
            ["rel-133", "rel-134"],
            ["rel-131", "rel-132"],
        ]
        assert [path["relation_ids"] for path in capped_explanations] == [["rel-133", "rel-134"]]
        assert [[relation.id for relation in path] for path in ranked_paths] == [
            ["rel-133", "rel-134"],
            ["rel-131", "rel-132"],
        ]
        assert [[relation.id for relation in path] for path in capped_paths] == [
            ["rel-133", "rel-134"]
        ]

    def test_explain_conflicts_ranks_by_distance_then_confidence(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(
            session,
            "claim-a",
            content="Alice likes coffee",
            entity_key="person:alice",
        )
        _seed_claim(
            session,
            "claim-b",
            content="Alice does not like coffee",
            entity_key="person:alice",
        )
        _seed_claim(session, "claim-c", content="Alice avoids caffeine", entity_key="person:alice")
        _seed_claim(session, "claim-d", content="Alice buys coffee", entity_key="person:alice")
        graph_store.add_relation(
            relation_id="rel-201",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.6,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-202",
            source_claim_id="claim-a",
            target_claim_id="claim-d",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.9,
            created_at="2026-03-19T12:00:30Z",
            updated_at="2026-03-19T12:00:30Z",
        )
        graph_store.add_relation(
            relation_id="rel-203",
            source_claim_id="claim-d",
            target_claim_id="claim-c",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.95,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        explanations = graph_store.explain_conflicts("claim-a", depth=2)

        assert [item["relation"]["id"] for item in explanations] == ["rel-201", "rel-203"]
        assert [item["distance"] for item in explanations] == [1, 2]

    def test_summarize_conflicts_groups_by_counterparty_claim(
        self,
        session: Session,
        graph_store: GraphStore,
    ) -> None:
        _seed_claim(session, "claim-a", content="Alice likes coffee", entity_key="person:alice")
        _seed_claim(
            session,
            "claim-b",
            content="Alice does not like coffee",
            entity_key="person:alice",
        )
        graph_store.add_relation(
            relation_id="rel-301",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.7,
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-302",
            source_claim_id="claim-b",
            target_claim_id="claim-a",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.9,
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )

        groups = graph_store.summarize_conflicts("claim-a", depth=1)

        assert len(groups) == 1
        assert groups[0]["counterparty_claim_id"] == "claim-b"
        assert groups[0]["counterparty_claim"] == {
            "id": "claim-b",
            "claim_type": "preference",
            "entity_key": "person:alice",
            "content": "Alice does not like coffee",
            "confidence": 0.9,
            "state": "active",
        }
        assert groups[0]["conflict_count"] == 2
        assert groups[0]["max_confidence"] == 0.9


class TestClassifySqliteIntegrityError:
    """Regression tests for Python 3.10 compat: integer-code classification fallback."""

    def _make_integrity_error(
        self, *, error_code: int | None = None, error_name: str | None = None
    ) -> IntegrityError:
        inner = Exception("test")
        exc = IntegrityError("INSERT ...", {}, inner)
        if error_code is not None:
            exc.orig = type(
                "FakeOrig", (), {"sqlite_errorcode": error_code, "sqlite_errorname": error_name}
            )()
        return exc

    def test_classify_foreign_key_by_integer_code(self) -> None:
        exc = self._make_integrity_error(error_code=787)
        assert GraphStore._classify_sqlite_integrity_error(exc) == "foreign_key"

    def test_classify_unique_by_integer_code(self) -> None:
        exc = self._make_integrity_error(error_code=2067)
        assert GraphStore._classify_sqlite_integrity_error(exc) == "unique"

    def test_classify_primary_key_by_integer_code(self) -> None:
        exc = self._make_integrity_error(error_code=1555)
        assert GraphStore._classify_sqlite_integrity_error(exc) == "primary_key"

    def test_classify_unknown_code_returns_none(self) -> None:
        exc = self._make_integrity_error(error_code=9999)
        assert GraphStore._classify_sqlite_integrity_error(exc) is None

    def test_classify_no_orig_returns_none(self) -> None:
        exc = IntegrityError("INSERT ...", {}, Exception("test"))
        exc.orig = None
        assert GraphStore._classify_sqlite_integrity_error(exc) is None


# ---------------------------------------------------------------------------
# relation_stats
# ---------------------------------------------------------------------------


class TestRelationStats:
    def test_empty_store_returns_zero(self, graph_store: GraphStore) -> None:
        stats = graph_store.relation_stats()
        assert stats["total"] == 0
        assert stats["by_type"] == {}
        assert stats["low_confidence_count"] == 0

    def test_counts_by_type(self, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-1",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-2",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.CONTRADICTS.value,
            confidence=0.9,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        stats = graph_store.relation_stats()
        assert stats["total"] == 2
        assert stats["by_type"]["IMPLIES"] == 1
        assert stats["by_type"]["CONTRADICTS"] == 1

    def test_counts_by_inferred_by(self, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-1",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="rule",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-2",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.7,
            evidence_ids=["ev-002"],
            inferred_by="llm",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        stats = graph_store.relation_stats()
        assert stats["by_inferred_by"]["rule"] == 1
        assert stats["by_inferred_by"]["llm"] == 1

    def test_low_confidence_count(self, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-low",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.3,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-high",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.9,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        stats = graph_store.relation_stats()
        assert stats["low_confidence_count"] == 1

    def test_confidence_distribution(self, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-1",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        stats = graph_store.relation_stats()
        assert "0.8" in stats["confidence_distribution"]
        assert stats["confidence_distribution"]["0.8"] == 1


class TestGetNeighborTraversals:
    """Edge case tests for get_neighbor_traversals."""

    def test_empty_graph_returns_empty(self, session: Session) -> None:
        store = GraphStore(session)
        session.merge(
            ClaimORM(
                id="isolated",
                claim_type="fact",
                entity_key="x",
                content="x",
                confidence=0.9,
                evidence_ids="[]",
                state="active",
                created_at="2026-01-01T00:00:00Z",
                metadata_json="{}",
            )
        )
        session.commit()
        result = store.get_neighbor_traversals("isolated")
        assert result == []

    def test_depth_zero_raises(self, session: Session) -> None:
        store = GraphStore(session)
        with pytest.raises(ValueError, match="depth must be >= 1"):
            store.get_neighbor_traversals("claim-a", depth=0)

    def test_self_loop_traversal(self, session: Session, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-self",
            source_claim_id="claim-a",
            target_claim_id="claim-a",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.5,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        result = graph_store.get_neighbor_traversals("claim-a", depth=1)
        assert len(result) == 1
        assert result[0].distance == 1

    def test_direction_out_only(self, session: Session, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-ab",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        result_out = graph_store.get_neighbor_traversals("claim-a", direction="out")
        assert len(result_out) == 1
        result_in = graph_store.get_neighbor_traversals("claim-b", direction="in")
        assert len(result_in) == 1
        result_none = graph_store.get_neighbor_traversals("claim-b", direction="out")
        assert len(result_none) == 0

    def test_relation_type_filter(self, session: Session, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-im",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-rt",
            source_claim_id="claim-a",
            target_claim_id="claim-c",
            relation_type=RelationType.RELATED_TO.value,
            confidence=0.6,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        result = graph_store.get_neighbor_traversals(
            "claim-a",
            relation_type=RelationType.IMPLIES.value,
        )
        assert len(result) == 1
        assert result[0].relation.relation_type == RelationType.IMPLIES.value

    def test_multi_hop_traversal(self, session: Session, graph_store: GraphStore) -> None:
        graph_store.add_relation(
            relation_id="rel-ab",
            source_claim_id="claim-a",
            target_claim_id="claim-b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-03-19T12:00:00Z",
            updated_at="2026-03-19T12:00:00Z",
        )
        graph_store.add_relation(
            relation_id="rel-bc",
            source_claim_id="claim-b",
            target_claim_id="claim-c",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.7,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-03-19T12:01:00Z",
            updated_at="2026-03-19T12:01:00Z",
        )
        result_d1 = graph_store.get_neighbor_traversals("claim-a", depth=1)
        assert len(result_d1) == 1
        assert result_d1[0].distance == 1

        result_d2 = graph_store.get_neighbor_traversals("claim-a", depth=2)
        assert len(result_d2) == 2
        distances = {t.distance for t in result_d2}
        assert distances == {1, 2}

    def test_disconnected_component_no_cross(self, session: Session) -> None:
        store = GraphStore(session)
        for cid in ("a", "b", "c", "d"):
            session.merge(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key=f"x:{cid}",
                    content=cid,
                    confidence=0.9,
                    evidence_ids="[]",
                    state="active",
                    created_at="2026-01-01T00:00:00Z",
                    metadata_json="{}",
                )
            )
        session.commit()
        store.add_relation(
            relation_id="r-ab",
            source_claim_id="a",
            target_claim_id="b",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
        store.add_relation(
            relation_id="r-cd",
            source_claim_id="c",
            target_claim_id="d",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
        result = store.get_neighbor_traversals("a", depth=2)
        claim_ids = {t.relation.target_claim_id for t in result}
        assert "b" in claim_ids
        assert "c" not in claim_ids
        assert "d" not in claim_ids

    def test_circular_path_visited_once(self, session: Session) -> None:
        store = GraphStore(session)
        for cid in ("x", "y", "z"):
            session.merge(
                ClaimORM(
                    id=cid,
                    claim_type="fact",
                    entity_key=f"x:{cid}",
                    content=cid,
                    confidence=0.9,
                    evidence_ids="[]",
                    state="active",
                    created_at="2026-01-01T00:00:00Z",
                    metadata_json="{}",
                )
            )
        session.commit()
        store.add_relation(
            relation_id="r-xy",
            source_claim_id="x",
            target_claim_id="y",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.8,
            evidence_ids=["ev-001"],
            inferred_by="system",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
        store.add_relation(
            relation_id="r-yz",
            source_claim_id="y",
            target_claim_id="z",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.7,
            evidence_ids=["ev-002"],
            inferred_by="system",
            created_at="2026-01-01T00:01:00Z",
            updated_at="2026-01-01T00:01:00Z",
        )
        store.add_relation(
            relation_id="r-zx",
            source_claim_id="z",
            target_claim_id="x",
            relation_type=RelationType.IMPLIES.value,
            confidence=0.6,
            evidence_ids=["ev-003"],
            inferred_by="system",
            created_at="2026-01-01T00:02:00Z",
            updated_at="2026-01-01T00:02:00Z",
        )
        result = store.get_neighbor_traversals("x", depth=3)
        relation_ids = [t.relation.id for t in result]
        # Each relation should appear at most once
        assert len(relation_ids) == len(set(relation_ids))


def test_get_neighbors_respects_min_confidence(graph_store: GraphStore) -> None:
    graph_store.add_relation(
        relation_id="r-high",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.9,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:00Z",
        updated_at="2026-04-01T00:00:00Z",
    )
    graph_store.add_relation(
        relation_id="r-low",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="RELATED_TO",
        confidence=0.5,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:01Z",
        updated_at="2026-04-01T00:00:01Z",
    )

    # Without filter: both neighbors
    neighbors = graph_store.get_neighbors("claim-a")
    neighbor_ids = {r.target_claim_id for r in neighbors}
    assert neighbor_ids == {"claim-b", "claim-c"}

    # With min_confidence=0.65: only high-confidence neighbor
    neighbors = graph_store.get_neighbors("claim-a", min_confidence=0.65)
    neighbor_ids = [r.target_claim_id for r in neighbors]
    assert neighbor_ids == ["claim-b"]


def test_get_neighbor_traversals_respects_min_confidence(graph_store: GraphStore) -> None:
    graph_store.add_relation(
        relation_id="r-high",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.8,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:00Z",
        updated_at="2026-04-01T00:00:00Z",
    )
    graph_store.add_relation(
        relation_id="r-low",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="RELATED_TO",
        confidence=0.4,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:01Z",
        updated_at="2026-04-01T00:00:01Z",
    )

    traversals = graph_store.get_neighbor_traversals("claim-a", min_confidence=0.65)
    relation_ids = [t.relation.id for t in traversals]
    assert relation_ids == ["r-high"]


def test_prune_low_confidence_relations_dry_run(graph_store: GraphStore) -> None:
    graph_store.add_relation(
        relation_id="r-high",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.9,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:00Z",
        updated_at="2026-04-01T00:00:00Z",
    )
    graph_store.add_relation(
        relation_id="r-low",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="RELATED_TO",
        confidence=0.5,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:01Z",
        updated_at="2026-04-01T00:00:01Z",
    )

    result = graph_store.prune_low_confidence_relations(0.65, dry_run=True)
    assert result["pruned_count"] == 1
    assert result["remaining_count"] == 1  # would remain after pruning (2 total - 1 pruned)
    assert result["threshold"] == 0.65
    assert result["dry_run"] is True


def test_prune_low_confidence_relations_execute(graph_store: GraphStore) -> None:
    graph_store.add_relation(
        relation_id="r-high",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.9,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:00Z",
        updated_at="2026-04-01T00:00:00Z",
    )
    graph_store.add_relation(
        relation_id="r-low",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="RELATED_TO",
        confidence=0.5,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:01Z",
        updated_at="2026-04-01T00:00:01Z",
    )

    result = graph_store.prune_low_confidence_relations(0.65, dry_run=False)
    assert result["pruned_count"] == 1
    assert result["remaining_count"] == 1
    assert result["dry_run"] is False

    # Verify only high-confidence relation remains
    traversals = graph_store.get_neighbor_traversals("claim-a")
    assert len(traversals) == 1
    assert traversals[0].relation.id == "r-high"


def test_prune_low_confidence_relations_with_type_filter(graph_store: GraphStore) -> None:
    graph_store.add_relation(
        relation_id="r-related-low",
        source_claim_id="claim-a",
        target_claim_id="claim-b",
        relation_type="RELATED_TO",
        confidence=0.5,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:00Z",
        updated_at="2026-04-01T00:00:00Z",
    )
    graph_store.add_relation(
        relation_id="r-implies-low",
        source_claim_id="claim-a",
        target_claim_id="claim-c",
        relation_type="IMPLIES",
        confidence=0.5,
        evidence_ids=[],
        inferred_by="system",
        created_at="2026-04-01T00:00:01Z",
        updated_at="2026-04-01T00:00:01Z",
    )

    # Only prune RELATED_TO
    result = graph_store.prune_low_confidence_relations(
        0.65, relation_type="RELATED_TO", dry_run=False
    )
    assert result["pruned_count"] == 1

    # IMPLIES relation should remain
    traversals = graph_store.get_neighbor_traversals("claim-a")
    assert len(traversals) == 1
    assert traversals[0].relation.id == "r-implies-low"
