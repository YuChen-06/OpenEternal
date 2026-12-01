"""Tests for the extraction web API endpoints.

Covers POST /api/extract and GET /api/extract/persons.
Uses FastAPI TestClient with a temp SQLite database and mocked LLM config.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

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


@dataclass
class _FakeLLMConfig:
    provider: str = "openai_compatible"
    base_url: str = "http://localhost:8080"
    model: str = "test-model"
    api_key: str = "test-key"
    temperature: float = 0.7
    extra_body: dict | None = None


@pytest.fixture(autouse=True)
def _mock_llm_config():
    """Patch load_llm_config so extraction endpoints don't need a real config.toml."""
    with patch(
        "web.server.deps.load_llm_config",
        return_value=_FakeLLMConfig(),
    ):
        yield


# ---------------------------------------------------------------------------
# POST /api/extract
# ---------------------------------------------------------------------------


class TestExtractEndpoint:
    def test_extract_empty_evidence(self, client: TestClient) -> None:
        """Extraction with no evidence returns success with zero counts."""
        resp = client.post("/api/extract", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["evidence_processed"] == 0
        assert data["claims_extracted"] == 0

    def test_extract_invalid_limit_too_low(self, client: TestClient) -> None:
        resp = client.post("/api/extract", json={"limit": 0})
        assert resp.status_code == 422

    def test_extract_invalid_limit_too_high(self, client: TestClient) -> None:
        resp = client.post("/api/extract", json={"limit": 99999})
        assert resp.status_code == 422

    def test_extract_runs_without_crashing(self, client: TestClient) -> None:
        """Extraction runs end-to-end without raising exceptions."""
        resp = client.post("/api/extract", json={"limit": 10})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_extract_returns_expected_fields(self, client: TestClient) -> None:
        """Response contains all expected summary fields."""
        resp = client.post("/api/extract", json={})
        assert resp.status_code == 200
        data = resp.json()
        assert "success" in data
        assert "evidence_processed" in data
        assert "claims_extracted" in data
        assert "claims_merged" in data
        assert "claims_blocked" in data
        assert "claims_flagged" in data
        assert "llm_failures" in data
        assert "duration_seconds" in data

    def test_extract_with_skip_claimed_evidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={"skip_claimed_evidence": True, "limit": 5},
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_extract_with_min_confidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={"min_confidence": 0.8},
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_extract_invalid_min_confidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={"min_confidence": 1.5},
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /api/extract/persons
# ---------------------------------------------------------------------------


class TestExtractPersonsEndpoint:
    def test_list_persons_empty(self, client: TestClient) -> None:
        """Persons list returns empty when no persons exist."""
        resp = client.get("/api/extract/persons")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["persons"] == []

    def test_list_persons_returns_structure(self, client: TestClient) -> None:
        """Response has correct structure."""
        resp = client.get("/api/extract/persons")
        assert resp.status_code == 200
        data = resp.json()
        assert "persons" in data
        assert "total" in data
        assert isinstance(data["persons"], list)
        assert isinstance(data["total"], int)
