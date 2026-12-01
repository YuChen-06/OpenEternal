"""Tests for the service layer (ServiceContext + ServiceResult)."""

from __future__ import annotations

from pathlib import Path

import pytest

from openeternal.core.evidence.factory import new_evidence
from openeternal.core.memory import Claim, ClaimState
from openeternal.infrastructure.db.claim_store import ClaimStore
from openeternal.infrastructure.db.connection import open_session, prepare_database
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.interfaces.errors import (
    NotFoundError,
    ValidationError,
)
from openeternal.interfaces.service import ServiceContext, _err, _handle, _ok
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# ServiceResult
# ---------------------------------------------------------------------------


class TestServiceResult:
    def test_ok_to_dict(self) -> None:
        r = _ok({"count": 5})
        assert r.success is True
        assert r.data == {"count": 5}
        assert r.to_dict() == {"success": True, "count": 5}

    def test_err_to_dict(self) -> None:
        r = _err("not found", "not_found")
        assert r.success is False
        assert r.error == "not found"
        assert r.to_dict() == {"success": False, "error": "not found", "error_code": "not_found"}

    def test_handle_known_service_error(self) -> None:
        r = _handle(ValidationError("bad input"))
        assert r.success is False
        assert r.error == "bad input"
        assert r.error_code == "validation_error"

    def test_handle_unknown_exception(self) -> None:
        r = _handle(RuntimeError("boom"))
        assert r.success is False
        assert "boom" in r.error
        assert r.error_code == "internal_error"


# ---------------------------------------------------------------------------
# ServiceContext lifecycle
# ---------------------------------------------------------------------------


class TestServiceContextLifecycle:
    def test_enter_creates_session(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        with ServiceContext(db_path) as ctx:
            assert ctx.session is not None

    def test_exit_closes_session(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        ctx = ServiceContext(db_path)
        with ctx:
            pass
        # After exit, accessing session should raise
        with pytest.raises(RuntimeError, match="not entered"):
            _ = ctx.session

    def test_readonly_context(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)
        with ServiceContext(db_path, readonly=True) as ctx:
            # Should be able to read
            result = ctx.list_claims()
            assert result.success is True

    def test_context_without_enter_raises(self) -> None:
        ctx = ServiceContext()
        with pytest.raises(RuntimeError, match="not entered"):
            _ = ctx.session


# ---------------------------------------------------------------------------
# Lazy stores
# ---------------------------------------------------------------------------


class TestLazyStores:
    def test_evidence_store_lazy(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        with ServiceContext(db_path) as ctx:
            store1 = ctx.evidence_store
            store2 = ctx.evidence_store
            assert store1 is store2  # same instance

    def test_claim_store_lazy(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        with ServiceContext(db_path) as ctx:
            store1 = ctx.claim_store
            store2 = ctx.claim_store
            assert store1 is store2

    def test_graph_store_lazy(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        with ServiceContext(db_path) as ctx:
            store1 = ctx.graph_store
            store2 = ctx.graph_store
            assert store1 is store2


# ---------------------------------------------------------------------------
# Core operations
# ---------------------------------------------------------------------------


def _seed_evidence(db_path: str) -> str:
    session = open_session(db_path)
    try:
        ev = new_evidence(
            content="Alice prefers tea over coffee.",
            source="test:seed",
            captured_at=utc_now_iso(),
            ingested_at=utc_now_iso(),
            type="text",
            metadata_json={},
        )
        EvidenceStore(session).upsert_many([ev])
        session.commit()
        return ev.id
    finally:
        session.close()


def _seed_claim(db_path: str, evidence_id: str) -> str:
    session = open_session(db_path)
    try:
        now = utc_now_iso()
        claim = Claim(
            id="test-claim-001",
            claim_type="preference",
            entity_key="person:alice",
            content="Alice prefers tea",
            confidence=0.9,
            evidence_ids=(evidence_id,),
            state=ClaimState.ACTIVE,
            created_at=now,
        )
        ClaimStore(session).insert(claim)
        session.commit()
        return claim.id
    finally:
        session.close()


class TestOperations:
    def test_search_evidence(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)
        _seed_evidence(db_path)

        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.search_evidence("tea")
            assert result.success is True
            assert result.data["count"] >= 1

    def test_list_claims(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)
        ev_id = _seed_evidence(db_path)
        _seed_claim(db_path, ev_id)

        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.list_claims(entity_key="person:alice")
            assert result.success is True
            assert result.data["count"] >= 1
            assert result.data["claims"][0]["entity_key"] == "person:alice"

    def test_list_claims_with_type_filter(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)
        ev_id = _seed_evidence(db_path)
        _seed_claim(db_path, ev_id)

        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.list_claims(claim_type="preference")
            assert result.success is True
            assert result.data["count"] >= 1

    def test_list_claims_empty(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.list_claims()
            assert result.success is True
            assert result.data["count"] == 0

    def test_tag_person(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)
        ev_id = _seed_evidence(db_path)

        with ServiceContext(db_path) as ctx:
            result = ctx.tag_person(ev_id, "person:alice")
            assert result.success is True
            assert result.data["changed"] is True
            assert "person:alice" in result.data["people"]

    def test_tag_person_not_found(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(NotFoundError):
            ctx.tag_person("nonexistent-id", "person:alice")


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


class TestErrorHandling:
    def test_graph_neighbors_invalid_depth(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path, readonly=True) as ctx, pytest.raises(ValidationError, match="depth"):
            ctx.graph_neighbors("any-id", depth=0)

    def test_graph_paths_invalid_max_paths(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path, readonly=True) as ctx, pytest.raises(ValidationError, match="max_paths"):
            ctx.graph_paths("a", "b", max_paths=0)

    def test_add_claim_invalid_confidence(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(ValidationError, match="confidence"):
            ctx.add_claim("fact", "person:alice", "test", "ev-id", confidence=1.5)

    def test_add_claim_evidence_not_found(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(NotFoundError, match="Evidence"):
            ctx.add_claim("fact", "person:alice", "test", "nonexistent-ev-id")

    def test_add_relation_invalid_confidence(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(ValidationError, match="confidence"):
            ctx.add_relation("a", "b", "IMPLIES", confidence=2.0)

    def test_add_relation_invalid_type(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(ValidationError, match="relation_type"):
            ctx.add_relation("a", "b", "INVALID")

    def test_ingest_file_not_found(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        prepare_database(db_path)

        with ServiceContext(db_path) as ctx, pytest.raises(NotFoundError, match="File not found"):
            ctx.ingest_file(str(tmp_path / "nonexistent.txt"))


# ---------------------------------------------------------------------------
# Auto commit/rollback via SessionScope
# ---------------------------------------------------------------------------


class TestSessionScope:
    def test_auto_commit_on_success(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        ev_id = _seed_evidence(db_path)

        # Write a claim inside ServiceContext — should auto-commit
        with ServiceContext(db_path) as ctx:
            now = utc_now_iso()
            claim = Claim(
                id="auto-commit-test",
                claim_type="fact",
                entity_key="person:bob",
                content="Bob likes coding",
                confidence=0.8,
                evidence_ids=(ev_id,),
                state=ClaimState.ACTIVE,
                created_at=now,
            )
            ctx.claim_store.insert(claim)

        # Verify it was committed
        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.list_claims(entity_key="person:bob")
            assert result.data["count"] == 1

    def test_auto_rollback_on_error(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "test.db")
        _seed_evidence(db_path)

        # Use session.add() directly (without store auto-commit) to test rollback
        from openeternal.infrastructure.db.models import ClaimORM

        with pytest.raises(ValueError, match="intentional"), ServiceContext(db_path) as ctx:
            orm = ClaimORM(
                id="rollback-test",
                claim_type="fact",
                entity_key="person:charlie",
                content="Charlie",
                confidence=0.7,
                evidence_ids="[]",
                state="active",
                created_at=utc_now_iso(),
            )
            ctx.session.add(orm)
            raise ValueError("intentional error")

        # Verify it was rolled back
        with ServiceContext(db_path, readonly=True) as ctx:
            result = ctx.list_claims(entity_key="person:charlie")
            assert result.data["count"] == 0
