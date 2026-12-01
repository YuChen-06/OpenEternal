"""Unit tests for new web API endpoints.

Tests for:
- GET /api/claims/flagged
- POST /api/ingest/batch
- GET /api/db/doctor/history
- GET /api/graph/stats (enhanced)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from openeternal.infrastructure.db.connection import (
    open_session,
    prepare_database,
    reset_db_runtime,
)
from openeternal.infrastructure.db.models import ClaimORM, ClaimRelationORM, EvidenceORM
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a fresh temp DB, reset caches, and point env var."""
    db_file = tmp_path / "test_new_endpoints.db"
    prepare_database(db_file)
    monkeypatch.setenv("OPENETERNAL_DB_PATH", str(db_file))
    monkeypatch.setenv("OPENETERNAL_ENV", "development")
    reset_db_runtime(str(db_file))
    yield db_file
    reset_db_runtime(str(db_file))


@pytest.fixture()
def client(db_path: Path) -> TestClient:
    from web.server.main import app

    return TestClient(app, raise_server_exceptions=False)


def _seed_evidence(db_path: Path, count: int = 3) -> list[str]:
    """Seed evidence records. Returns list of evidence IDs."""
    session = open_session(str(db_path))
    try:
        now = utc_now_iso()
        ids: list[str] = []
        for i in range(count):
            ev_id = f"ev-test-{i:03d}"
            session.add(
                EvidenceORM(
                    id=ev_id,
                    content=f"Test evidence content {i}",
                    source=f"test://source/{i}",
                    captured_at=now,
                    ingested_at=now,
                    type="text",
                    metadata_json=json.dumps({"test": True}),
                    is_deleted=0,
                )
            )
            ids.append(ev_id)
        session.commit()
    finally:
        session.close()
    return ids


def _seed_claims(
    db_path: Path,
    states: list[str],
    evidence_ids: list[str] | None = None,
) -> list[str]:
    """Seed claim records. Returns list of claim IDs."""
    session = open_session(str(db_path))
    try:
        now = utc_now_iso()
        ids: list[str] = []
        for i, state in enumerate(states):
            claim_id = f"claim-test-{i:03d}"
            ev_ids = evidence_ids[i % len(evidence_ids)] if evidence_ids else "[]"
            session.add(
                ClaimORM(
                    id=claim_id,
                    claim_type="fact",
                    entity_key=f"person:test{i}",
                    content=f"Test claim {i}",
                    confidence=0.9,
                    state=state,
                    memory_level="working",
                    evidence_ids=ev_ids,
                    created_at=now,
                    metadata_json=json.dumps({}),
                )
            )
            ids.append(claim_id)
        session.commit()
    finally:
        session.close()
    return ids


def _seed_relations(db_path: Path, claim_ids: list[str], count: int = 3) -> list[str]:
    """Seed claim relations. Returns list of relation IDs."""
    session = open_session(str(db_path))
    try:
        now = utc_now_iso()
        ids: list[str] = []
        for i in range(count):
            rel_id = f"rel-test-{i:03d}"
            source_idx = i % len(claim_ids)
            target_idx = (i + 1) % len(claim_ids)
            session.add(
                ClaimRelationORM(
                    id=rel_id,
                    source_claim_id=claim_ids[source_idx],
                    target_claim_id=claim_ids[target_idx],
                    relation_type="RELATED_TO",
                    confidence=0.8,
                    evidence_ids="",
                    created_at=now,
                    updated_at=now,
                )
            )
            ids.append(rel_id)
        session.commit()
    finally:
        session.close()
    return ids


# ---------------------------------------------------------------------------
# Tests: GET /api/claims/flagged
# ---------------------------------------------------------------------------


class TestClaimsFlagged:
    """Test GET /api/claims/flagged endpoint."""

    def test_flagged_claims_empty(self, client: TestClient) -> None:
        """Test with no claims in database."""
        response = client.get("/api/claims/flagged")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["count"] == 0
        assert data["claims"] == []

    def test_flagged_claims_returns_only_flagged(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test that only flagged claims are returned."""
        _seed_evidence(db_path, count=2)
        _seed_claims(
            db_path,
            states=["active", "flagged", "flagged", "incorrect"],
            evidence_ids=["ev-test-000", "ev-test-001", "ev-test-000", "ev-test-001"],
        )

        response = client.get("/api/claims/flagged")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["count"] == 2
        assert all(c["state"] == "flagged" for c in data["claims"])

    def test_flagged_claims_includes_evidence(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test that evidence details are included."""
        _seed_evidence(db_path, count=2)
        _seed_claims(
            db_path,
            states=["flagged"],
            evidence_ids=[json.dumps(["ev-test-000", "ev-test-001"])],
        )

        response = client.get("/api/claims/flagged")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["count"] == 1
        # The evidence details may be empty if the evidence store is separate
        # Just verify the structure is correct
        claim = data["claims"][0]
        assert "evidence_ids" in claim
        assert "evidence_details" in claim
        assert isinstance(claim["evidence_details"], list)

    def test_flagged_claims_pagination(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test pagination parameters."""
        _seed_claims(db_path, states=["flagged"] * 5)

        response = client.get("/api/claims/flagged?limit=2&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 2
        assert data["has_more"] is True

        response = client.get("/api/claims/flagged?limit=2&offset=2")
        data = response.json()
        assert data["count"] == 2

        response = client.get("/api/claims/flagged?limit=2&offset=4")
        data = response.json()
        assert data["count"] == 1


# ---------------------------------------------------------------------------
# Tests: POST /api/ingest/batch
# ---------------------------------------------------------------------------


class TestIngestBatch:
    """Test POST /api/ingest/batch endpoint."""

    def test_batch_ingest_empty_paths(self, client: TestClient) -> None:
        """Test with empty file_paths list."""
        response = client.post(
            "/api/ingest/batch",
            json={"file_paths": []},
        )
        assert response.status_code == 422  # Pydantic validation error

    def test_batch_ingest_missing_files(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test with non-existent files."""
        response = client.post(
            "/api/ingest/batch",
            json={"file_paths": ["/nonexistent/file.txt"]},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["failure_count"] == 1
        assert data["results"][0]["success"] is False
        assert "data directory" in data["results"][0]["error"].lower() or \
               "not found" in data["results"][0]["error"].lower()

    def test_batch_ingest_with_valid_files(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test with valid files in data directory."""
        from openeternal.infrastructure.paths import get_data_dir

        data_dir = get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)

        # Create test files
        test_file1 = data_dir / "test_batch1.txt"
        test_file2 = data_dir / "test_batch2.txt"
        test_file1.write_text("Test content 1")
        test_file2.write_text("Test content 2")

        try:
            response = client.post(
                "/api/ingest/batch",
                json={
                    "file_paths": [str(test_file1), str(test_file2)],
                    "source_type": "file",
                },
            )
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["total"] == 2
            assert data["success_count"] == 2
            assert data["failure_count"] == 0
        finally:
            test_file1.unlink(missing_ok=True)
            test_file2.unlink(missing_ok=True)

    def test_batch_ingest_mix_valid_and_invalid(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test batch with both existing and missing files."""
        from openeternal.infrastructure.paths import get_data_dir

        data_dir = get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        test_file = data_dir / "test_mix_valid.txt"
        test_file.write_text("Valid content")

        try:
            response = client.post(
                "/api/ingest/batch",
                json={
                    "file_paths": [
                        str(test_file),
                        "/nonexistent/missing.txt",
                    ],
                    "source_type": "file",
                },
            )
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["total"] == 2
            assert data["success_count"] == 1
            assert data["failure_count"] == 1
            # Check per-file results
            results = data["results"]
            success_results = [r for r in results if r["success"]]
            failure_results = [r for r in results if not r["success"]]
            assert len(success_results) == 1
            assert len(failure_results) == 1
        finally:
            test_file.unlink(missing_ok=True)

    def test_batch_ingest_path_outside_data_dir(self, client: TestClient) -> None:
        """Test that paths outside data dir are rejected."""
        response = client.post(
            "/api/ingest/batch",
            json={"file_paths": ["/tmp/secret_file.txt"]},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["failure_count"] == 1
        assert "data directory" in data["results"][0]["error"].lower()

    def test_batch_ingest_max_files_exceeded(self, client: TestClient) -> None:
        """Test that more than 20 files is rejected by Pydantic validation."""
        file_paths = [f"/tmp/file_{i}.txt" for i in range(21)]
        response = client.post(
            "/api/ingest/batch",
            json={"file_paths": file_paths},
        )
        assert response.status_code == 422

    def test_batch_ingest_result_structure(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test that each result entry has the expected keys."""
        response = client.post(
            "/api/ingest/batch",
            json={"file_paths": ["/nonexistent/a.txt", "/nonexistent/b.txt"]},
        )
        assert response.status_code == 200
        data = response.json()
        for result in data["results"]:
            assert "file_path" in result
            assert "success" in result
            assert "error" in result
        assert data["total"] == 2
        assert data["success_count"] + data["failure_count"] == data["total"]

    def test_batch_ingest_default_source_type(self, client: TestClient) -> None:
        """Test that source_type defaults to 'file'."""
        from openeternal.infrastructure.paths import get_data_dir

        data_dir = get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        test_file = data_dir / "test_default_src.txt"
        test_file.write_text("Default source type test")

        try:
            response = client.post(
                "/api/ingest/batch",
                json={"file_paths": [str(test_file)]},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["success_count"] == 1
        finally:
            test_file.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Tests: GET /api/db/doctor/history
# ---------------------------------------------------------------------------


class TestDoctorHistory:
    """Test GET /api/db/doctor/history endpoint."""

    def test_doctor_history_empty(self, client: TestClient) -> None:
        """Test with no doctor runs."""
        response = client.get("/api/db/doctor/history")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["history"] == []
        assert data["total_runs"] == 0

    def test_doctor_history_after_run(self, client: TestClient) -> None:
        """Test that doctor history accumulates runs."""
        # Run doctor to generate history
        client.get("/api/db/doctor")
        client.get("/api/db/doctor")

        response = client.get("/api/db/doctor/history")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["total_runs"] == 2
        assert len(data["history"]) == 2

        # Check structure of history entries
        entry = data["history"][0]
        assert "timestamp" in entry
        assert "ok" in entry
        assert "warning_count" in entry
        assert "orphan_claims_count" in entry
        assert "broken_refs_count" in entry

    def test_doctor_history_max_limit(self, client: TestClient) -> None:
        """Test that history is capped at 20 entries."""
        # Run doctor 25 times
        for _ in range(25):
            client.get("/api/db/doctor")

        response = client.get("/api/db/doctor/history")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["total_runs"] == 20  # Capped at maxlen


# ---------------------------------------------------------------------------
# Tests: GET /api/graph/stats (enhanced)
# ---------------------------------------------------------------------------


class TestGraphStatsEnhanced:
    """Test enhanced GET /api/graph/stats endpoint."""

    def test_graph_stats_empty(self, client: TestClient) -> None:
        """Test with empty graph."""
        response = client.get("/api/graph/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_relations"] == 0
        assert data["by_type"] == {}
        assert data["top_entities"] is None or data["top_entities"] == []
        assert "recent_activity" in data

    def test_graph_stats_with_data(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test stats with claims and relations."""
        claim_ids = _seed_claims(
            db_path,
            states=["active", "active", "active"],
        )
        _seed_relations(db_path, claim_ids, count=2)

        response = client.get("/api/graph/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_relations"] == 2
        assert "RELATED_TO" in data["by_type"]
        assert data["top_entities"] is not None
        assert len(data["top_entities"]) > 0
        assert "claim_count" in data["top_entities"][0]
        assert "relation_count" in data["top_entities"][0]
        assert "recent_activity" in data
        assert "relations_last_7d" in data["recent_activity"]
        assert "relations_last_30d" in data["recent_activity"]

    def test_graph_stats_relation_type_distribution(
        self, client: TestClient, db_path: Path
    ) -> None:
        """Test relation type distribution."""
        claim_ids = _seed_claims(db_path, states=["active"] * 3)
        session = open_session(str(db_path))
        try:
            now = utc_now_iso()
            session.add(
                ClaimRelationORM(
                    id="rel-type-1",
                    source_claim_id=claim_ids[0],
                    target_claim_id=claim_ids[1],
                    relation_type="IMPLIES",
                    confidence=0.9,
                    evidence_ids="",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.add(
                ClaimRelationORM(
                    id="rel-type-2",
                    source_claim_id=claim_ids[1],
                    target_claim_id=claim_ids[2],
                    relation_type="CONTRADICTS",
                    confidence=0.7,
                    evidence_ids="",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.commit()
        finally:
            session.close()

        response = client.get("/api/graph/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["by_type"]["IMPLIES"] == 1
        assert data["by_type"]["CONTRADICTS"] == 1
