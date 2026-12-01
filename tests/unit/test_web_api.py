"""Tests for the FastAPI web API layer.

Uses FastAPI TestClient to verify all endpoints, error handling,
input validation, and the health check.
"""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    from fastapi.testclient import TestClient

    _HAS_FASTAPI = True
except ModuleNotFoundError:
    _HAS_FASTAPI = False

from openeternal.infrastructure.db.connection import prepare_database, reset_db_runtime

pytestmark = pytest.mark.skipif(not _HAS_FASTAPI, reason="fastapi not installed")

if _HAS_FASTAPI:
    from web.server.main import app


@pytest.fixture(autouse=True)
def _reset_runtime(tmp_path: Path):
    """Reset DB runtime caches and set DB path for each test."""
    db_path = str(tmp_path / "test.db")
    prepare_database(db_path)
    import os

    os.environ["OPENETERNAL_DB_PATH"] = db_path
    os.environ["OPENETERNAL_ENV"] = "development"
    yield
    os.environ.pop("OPENETERNAL_DB_PATH", None)
    os.environ.pop("OPENETERNAL_ENV", None)
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_returns_ok(self, client: TestClient) -> None:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "version" in data


# ---------------------------------------------------------------------------
# Evidence endpoints
# ---------------------------------------------------------------------------


class TestEvidence:
    def test_search_evidence_empty(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/search", params={"query": "test"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_search_evidence_missing_query(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/search")
        assert resp.status_code == 422  # Pydantic validation error


# ---------------------------------------------------------------------------
# Claims endpoints
# ---------------------------------------------------------------------------


class TestClaims:
    def test_list_claims_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_add_claim_invalid_confidence(self, client: TestClient) -> None:
        resp = client.post("/api/claims", json={
            "claim_type": "fact",
            "entity_key": "person:test",
            "content": "test",
            "evidence_id": "nonexistent",
            "confidence": 2.0,
        })
        assert resp.status_code == 422  # Pydantic validation


# ---------------------------------------------------------------------------
# Graph endpoints
# ---------------------------------------------------------------------------


class TestGraph:
    def test_graph_neighbors_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/neighbors")
        assert resp.status_code == 422

    def test_graph_explain_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/explain")
        assert resp.status_code == 422

    def test_graph_conflicts_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/conflicts")
        assert resp.status_code == 422

    def test_graph_paths_missing_params(self, client: TestClient) -> None:
        resp = client.get("/api/graph/paths")
        assert resp.status_code == 422

    def test_add_relation_invalid_type(self, client: TestClient) -> None:
        resp = client.post("/api/graph/relations", json={
            "source_claim_id": "a",
            "target_claim_id": "b",
            "relation_type": "INVALID",
        })
        assert resp.status_code == 422  # Literal validation


# ---------------------------------------------------------------------------
# Recall / Person endpoints
# ---------------------------------------------------------------------------


class TestRecall:
    def test_person_card_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/persons/nonexistent/card")
        assert resp.status_code == 404
        data = resp.json()
        assert data["success"] is False
        assert data["error_code"] == "not_found"


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


class TestErrorHandling:
    def test_service_error_returns_json(self, client: TestClient) -> None:
        """ServiceError should be caught by global handler and return JSON."""
        # ingest a file outside data dir triggers 403
        resp = client.post("/api/ingest", json={
            "file_path": "/nonexistent/file.txt",
        })
        assert resp.status_code == 403
        data = resp.json()
        assert "error" in data or "detail" in data

    def test_404_unknown_route(self, client: TestClient) -> None:
        resp = client.get("/api/nonexistent")
        assert resp.status_code == 404
