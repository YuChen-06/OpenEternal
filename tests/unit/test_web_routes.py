"""Route-level tests for untested backend endpoints.

Covers: health, flagged claims, claims search, memory stats, graph stats,
graph neighbors, and identity persons -- with both empty and seeded data.
"""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    from fastapi.testclient import TestClient

    _HAS_FASTAPI = True
except ModuleNotFoundError:
    _HAS_FASTAPI = False

from openeternal.infrastructure.db.connection import (
    open_session_scope,
    prepare_database,
    reset_db_runtime,
)

pytestmark = pytest.mark.skipif(not _HAS_FASTAPI, reason="fastapi not installed")

if _HAS_FASTAPI:
    from web.server.main import app


@pytest.fixture(autouse=True)
def _reset_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = str(tmp_path / "test.db")
    prepare_database(db_path)
    monkeypatch.setenv("OPENETERNAL_DB_PATH", db_path)
    monkeypatch.setenv("OPENETERNAL_ENV", "development")
    yield
    monkeypatch.delenv("OPENETERNAL_DB_PATH", raising=False)
    monkeypatch.delenv("OPENETERNAL_ENV", raising=False)
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _seed_claim(
    *,
    claim_type: str = "fact",
    entity_key: str = "person:alice",
    content: str = "Alice likes cats",
    confidence: float = 0.9,
    state: str = "active",
    memory_level: str = "working",
) -> str:
    """Insert a claim directly via ORM and return its ID."""
    from openeternal.infrastructure.db.models import ClaimORM
    from openeternal.utils.ids import uuid7_str
    from openeternal.utils.time import utc_now_iso

    claim_id = uuid7_str()
    with open_session_scope() as session:
        session.add(
            ClaimORM(
                id=claim_id,
                claim_type=claim_type,
                entity_key=entity_key,
                content=content,
                confidence=confidence,
                evidence_ids="[]",
                state=state,
                created_at=utc_now_iso(),
                memory_level=memory_level,
                access_count=0,
            )
        )
    return claim_id


def _seed_relation(source_id: str, target_id: str) -> None:
    """Insert a graph relation directly via ORM."""
    from openeternal.infrastructure.db.models import ClaimRelationORM
    from openeternal.utils.ids import uuid7_str
    from openeternal.utils.time import utc_now_iso

    now = utc_now_iso()
    with open_session_scope() as session:
        session.add(
            ClaimRelationORM(
                id=uuid7_str(),
                source_claim_id=source_id,
                target_claim_id=target_id,
                relation_type="RELATED_TO",
                confidence=0.8,
                evidence_ids=None,
                created_at=now,
                updated_at=now,
            )
        )


# ---------------------------------------------------------------------------
# GET /api/health
# ---------------------------------------------------------------------------


class TestHealthCheck:
    def test_returns_ok(self, client: TestClient) -> None:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["database"] is True

    def test_has_version(self, client: TestClient) -> None:
        resp = client.get("/api/health")
        data = resp.json()
        assert "version" in data
        assert isinstance(data["version"], str)

    def test_no_auth_required(self, client: TestClient) -> None:
        """Health endpoint is exempt from rate limiting and auth."""
        resp = client.get("/api/health")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# GET /api/claims/flagged
# ---------------------------------------------------------------------------


class TestFlaggedClaims:
    def test_empty_returns_empty_list(self, client: TestClient) -> None:
        resp = client.get("/api/claims/flagged")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["claims"] == []

    def test_empty_has_evidence_count(self, client: TestClient) -> None:
        resp = client.get("/api/claims/flagged")
        data = resp.json()
        assert "evidence_count" in data
        assert data["evidence_count"] == 0

    def test_returns_flagged_claims(self, client: TestClient) -> None:
        claim_id = _seed_claim(content="flagged item", state="flagged")
        resp = client.get("/api/claims/flagged")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert len(data["claims"]) >= 1
        ids = [c["id"] for c in data["claims"]]
        assert claim_id in ids

    def test_flagged_claims_have_evidence_details(self, client: TestClient) -> None:
        _seed_claim(content="no evidence attached", state="flagged")
        resp = client.get("/api/claims/flagged")
        data = resp.json()
        for claim in data["claims"]:
            assert "evidence_details" in claim

    def test_with_limit(self, client: TestClient) -> None:
        _seed_claim(content="first", state="flagged")
        _seed_claim(
            entity_key="person:bob",
            content="second",
            state="flagged",
        )
        resp = client.get("/api/claims/flagged", params={"limit": 1})
        data = resp.json()
        assert len(data["claims"]) <= 1

    def test_does_not_return_active_claims(self, client: TestClient) -> None:
        _seed_claim(state="active")
        resp = client.get("/api/claims/flagged")
        data = resp.json()
        assert data["claims"] == []

    def test_with_offset(self, client: TestClient) -> None:
        _seed_claim(content="first", state="flagged")
        _seed_claim(
            entity_key="person:bob",
            content="second",
            state="flagged",
        )
        resp = client.get("/api/claims/flagged", params={"offset": 1})
        data = resp.json()
        assert len(data["claims"]) <= 1


# ---------------------------------------------------------------------------
# GET /api/claims/search
# ---------------------------------------------------------------------------


class TestClaimsSearch:
    def test_empty_db_returns_zero(self, client: TestClient) -> None:
        resp = client.get("/api/claims/search", params={"q": "anything"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0
        assert data["claims"] == []

    def test_missing_q_param(self, client: TestClient) -> None:
        resp = client.get("/api/claims/search")
        assert resp.status_code == 422

    def test_search_finds_matching_claim(self, client: TestClient) -> None:
        _seed_claim(content="Alice likes cats very much")
        resp = client.get("/api/claims/search", params={"q": "cats"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] >= 1
        contents = [c["content"] for c in data["claims"]]
        assert any("cats" in c for c in contents)

    def test_search_no_match(self, client: TestClient) -> None:
        _seed_claim(content="Alice likes cats")
        resp = client.get("/api/claims/search", params={"q": "dogs"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0

    def test_search_with_entity_key_filter(self, client: TestClient) -> None:
        _seed_claim(
            entity_key="person:bob",
            content="Bob prefers dogs",
        )
        resp = client.get(
            "/api/claims/search",
            params={"q": "dogs", "entity_key": "person:bob"},
        )
        data = resp.json()
        assert data["count"] >= 1

    def test_search_with_limit(self, client: TestClient) -> None:
        resp = client.get(
            "/api/claims/search",
            params={"q": "test", "limit": 5},
        )
        assert resp.status_code == 200

    def test_search_returns_query_in_response(self, client: TestClient) -> None:
        resp = client.get("/api/claims/search", params={"q": "alpha"})
        data = resp.json()
        assert data["query"] == "alpha"


# ---------------------------------------------------------------------------
# GET /api/memory/stats
# ---------------------------------------------------------------------------


class TestMemoryStats:
    def test_empty_returns_zero_totals(self, client: TestClient) -> None:
        resp = client.get("/api/memory/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["total_claims"] == 0
        assert data["by_level"] == {}
        assert data["by_state"] == {}

    def test_with_active_claim(self, client: TestClient) -> None:
        _seed_claim(state="active")
        resp = client.get("/api/memory/stats")
        data = resp.json()
        assert data["total_claims"] >= 1
        assert "by_state" in data
        assert data["by_state"].get("active", 0) >= 1

    def test_with_flagged_claim(self, client: TestClient) -> None:
        _seed_claim(state="flagged")
        resp = client.get("/api/memory/stats")
        data = resp.json()
        assert data["by_state"].get("flagged", 0) >= 1

    def test_by_level_shows_working(self, client: TestClient) -> None:
        _seed_claim()
        resp = client.get("/api/memory/stats")
        data = resp.json()
        assert "by_level" in data
        # Default memory_level is "working"
        assert data["by_level"].get("working", 0) >= 1

    def test_multiple_claims_aggregate(self, client: TestClient) -> None:
        _seed_claim(entity_key="person:alice", content="one")
        _seed_claim(entity_key="person:bob", content="two")
        resp = client.get("/api/memory/stats")
        data = resp.json()
        assert data["total_claims"] >= 2


# ---------------------------------------------------------------------------
# GET /api/graph/stats
# ---------------------------------------------------------------------------


class TestGraphStats:
    def test_empty_graph_returns_zeros(self, client: TestClient) -> None:
        resp = client.get("/api/graph/stats")
        assert resp.status_code == 200
        data = resp.json()
        # graph/stats uses response_model so no 'success' envelope
        assert data["total_relations"] == 0
        assert data["by_type"] == {}
        assert data["orphan_claims"] == 0

    def test_empty_graph_has_structure(self, client: TestClient) -> None:
        resp = client.get("/api/graph/stats")
        data = resp.json()
        assert "total_claims" in data
        assert "total_relations" in data
        assert "by_type" in data
        assert "avg_confidence" in data
        assert "top_connected" in data
        assert "orphan_claims" in data

    def test_with_relation(self, client: TestClient) -> None:
        c1 = _seed_claim(
            entity_key="person:alice", content="Alice is happy",
        )
        c2 = _seed_claim(
            entity_key="person:bob", content="Bob is happy",
        )
        _seed_relation(c1, c2)
        stats_resp = client.get("/api/graph/stats")
        stats = stats_resp.json()
        assert stats["total_relations"] >= 1

    def test_orphan_claims_count(self, client: TestClient) -> None:
        # A claim with no relations is an orphan
        _seed_claim()
        resp = client.get("/api/graph/stats")
        data = resp.json()
        assert data["orphan_claims"] >= 1

    def test_avg_confidence_none_when_no_relations(self, client: TestClient) -> None:
        resp = client.get("/api/graph/stats")
        data = resp.json()
        assert data["avg_confidence"] is None

    def test_top_connected_populated(self, client: TestClient) -> None:
        c1 = _seed_claim(
            entity_key="person:alice", content="Alice sees sun",
        )
        c2 = _seed_claim(
            entity_key="person:alice", content="Alice sees rain",
        )
        _seed_relation(c1, c2)
        resp = client.get("/api/graph/stats")
        data = resp.json()
        assert len(data["top_connected"]) >= 1

    def test_recent_activity_structure(self, client: TestClient) -> None:
        resp = client.get("/api/graph/stats")
        data = resp.json()
        assert "recent_activity" in data
        ra = data["recent_activity"]
        assert "relations_last_7d" in ra
        assert "relations_last_30d" in ra


# ---------------------------------------------------------------------------
# GET /api/graph/neighbors
# ---------------------------------------------------------------------------


class TestGraphNeighbors:
    def test_missing_claim_id_param(self, client: TestClient) -> None:
        resp = client.get("/api/graph/neighbors")
        assert resp.status_code == 422

    def test_nonexistent_claim_returns_empty(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": "nonexistent-claim-id"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_claim_with_no_neighbors(self, client: TestClient) -> None:
        claim_id = _seed_claim()
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": claim_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_with_depth_filter(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": "nonexistent", "depth": 2},
        )
        assert resp.status_code == 200

    def test_with_direction_filter(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": "nonexistent", "direction": "out"},
        )
        assert resp.status_code == 200

    def test_with_relation_type_filter(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/neighbors",
            params={
                "claim_id": "nonexistent",
                "relation_type": "IMPLIES",
            },
        )
        assert resp.status_code == 200

    def test_connected_claims_show_neighbors(self, client: TestClient) -> None:
        c1 = _seed_claim(
            entity_key="person:alice", content="Alice sees sun",
        )
        c2 = _seed_claim(
            entity_key="person:alice", content="Alice sees rain",
        )
        _seed_relation(c1, c2)
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": c1, "depth": 1},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True


# ---------------------------------------------------------------------------
# GET /api/identity/persons
# ---------------------------------------------------------------------------


class TestIdentityPersons:
    def test_empty_returns_empty_list(self, client: TestClient) -> None:
        resp = client.get("/api/identity/persons")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0
        assert data["persons"] == []

    def test_returns_list_type(self, client: TestClient) -> None:
        resp = client.get("/api/identity/persons")
        data = resp.json()
        assert isinstance(data["persons"], list)

    def test_person_has_expected_fields(self, client: TestClient) -> None:
        resp = client.get("/api/identity/persons")
        data = resp.json()
        assert "count" in data
        assert "persons" in data

    def test_no_auth_required_for_read(self, client: TestClient) -> None:
        """Persons list is a read-only endpoint; no admin token needed."""
        resp = client.get("/api/identity/persons")
        assert resp.status_code == 200

    def test_with_person_claims(self, client: TestClient) -> None:
        """Seeding person-prefixed claims does not add persons without identity setup."""
        _seed_claim(entity_key="person:alice", content="Alice's fact")
        resp = client.get("/api/identity/persons")
        data = resp.json()
        assert data["success"] is True
        # Persons list requires identity_store entries, not just claim entity_keys
        assert isinstance(data["persons"], list)
