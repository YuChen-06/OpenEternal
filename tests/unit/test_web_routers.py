"""Comprehensive router tests for all 6 web API routers.

Uses FastAPI TestClient. Each router gets happy-path, error-path, and
empty-result tests. Seeds minimal data via temp SQLite + ServiceContext.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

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
    os.environ["OPENETERNAL_ADMIN_TOKEN"] = "test-admin-token"
    os.environ["OPENETERNAL_ENV"] = "development"
    yield
    os.environ.pop("OPENETERNAL_DB_PATH", None)
    os.environ.pop("OPENETERNAL_ADMIN_TOKEN", None)
    os.environ.pop("OPENETERNAL_ENV", None)
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Settings router
# ---------------------------------------------------------------------------


class TestSettingsRouter:
    def test_get_llm_settings_returns_structure(self, client: TestClient) -> None:
        resp = client.get("/api/settings/llm")
        assert resp.status_code == 200
        data = resp.json()
        assert "default_provider" in data
        assert "providers" in data

    def test_update_llm_settings_roundtrip(self, client: TestClient) -> None:
        update = {
            "default_provider": "test_provider",
            "providers": {
                "test_provider": {
                    "base_url": "http://localhost:8080",
                    "model": "test-model",
                },
            },
        }
        resp = client.put(
            "/api/settings/llm",
            json=update,
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["default_provider"] == "test_provider"
        assert "test_provider" in data["providers"]

    def test_get_dream_settings_returns_structure(self, client: TestClient) -> None:
        resp = client.get("/api/settings/dream")
        assert resp.status_code == 200
        data = resp.json()
        assert "trigger_mode" in data
        assert "halflife_days" in data
        assert "idle_minutes" in data


# ---------------------------------------------------------------------------
# Conversations router
# ---------------------------------------------------------------------------


class TestConversationsRouter:
    def test_list_conversations_empty(self, client: TestClient) -> None:
        resp = client.get("/api/conversations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["conversations"] == []

    def test_create_conversation(self, client: TestClient) -> None:
        resp = client.post(
            "/api/conversations",
            json={"title": "Test Chat", "memory_mode": "manual"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        conv = data["conversation"]
        assert conv["title"] == "Test Chat"
        assert conv["memory_mode"] == "manual"
        assert "id" in conv

    def test_get_conversation_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/conversations/nonexistent")
        assert resp.status_code == 404

    def test_get_conversation_with_messages(self, client: TestClient) -> None:
        create = client.post(
            "/api/conversations",
            json={"title": "Chat"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        conv_id = create.json()["conversation"]["id"]
        resp = client.get(f"/api/conversations/{conv_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["conversation"]["id"] == conv_id
        assert data["messages"] == []

    def test_delete_conversation(self, client: TestClient) -> None:
        create = client.post(
            "/api/conversations",
            json={"title": "To Delete"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        conv_id = create.json()["conversation"]["id"]
        resp = client.delete(
            f"/api/conversations/{conv_id}",
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True
        # Verify it's gone
        resp = client.get(f"/api/conversations/{conv_id}")
        assert resp.status_code == 404

    def test_delete_conversation_not_found(self, client: TestClient) -> None:
        resp = client.delete(
            "/api/conversations/nonexistent",
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404

    def test_update_conversation_title(self, client: TestClient) -> None:
        create = client.post(
            "/api/conversations",
            json={"title": "Original"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        conv_id = create.json()["conversation"]["id"]
        resp = client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "Updated"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        assert resp.json()["conversation"]["title"] == "Updated"

    def test_update_conversation_not_found(self, client: TestClient) -> None:
        resp = client.patch(
            "/api/conversations/nonexistent",
            json={"title": "Nope"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404

    def test_get_messages_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/conversations/nonexistent/messages")
        assert resp.status_code == 404

    def test_create_conversation_with_person_key(self, client: TestClient) -> None:
        resp = client.post(
            "/api/conversations",
            json={"title": "Person Chat", "person_key": "person:alice"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        conv = resp.json()["conversation"]
        assert conv["person_key"] == "person:alice"

    def test_create_conversation_invalid_memory_mode(self, client: TestClient) -> None:
        resp = client.post(
            "/api/conversations",
            json={"title": "Bad", "memory_mode": "invalid"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Recall router
# ---------------------------------------------------------------------------


class TestRecallRouter:
    def test_person_card_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/persons/nonexistent/card")
        assert resp.status_code == 404
        data = resp.json()
        assert data["success"] is False

    def test_ingest_nonexistent_file(self, client: TestClient) -> None:
        resp = client.post(
            "/api/ingest",
            json={"file_path": "/nonexistent/path.txt"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        # Path is outside the data directory, so security check returns 403
        assert resp.status_code == 403

    def test_tag_person_missing_evidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/tag",
            json={"evidence_id": "nonexistent", "person_key": "person:test"},
        )
        assert resp.status_code in (404, 500)


# ---------------------------------------------------------------------------
# Evidence router
# ---------------------------------------------------------------------------


class TestEvidenceRouter:
    def test_search_empty_query_result(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/search", params={"query": "nothing"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_search_missing_query(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/search")
        assert resp.status_code == 422

    def test_search_with_limit(self, client: TestClient) -> None:
        resp = client.get(
            "/api/evidence/search",
            params={"query": "test", "limit": 5},
        )
        assert resp.status_code == 200

    def test_list_evidence_empty(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/list")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0
        assert data["evidence"] == []

    def test_list_evidence_with_limit(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/list", params={"limit": 5})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_list_evidence_with_source_type_filter(self, client: TestClient) -> None:
        resp = client.get(
            "/api/evidence/list",
            params={"source_type": "text"},
        )
        assert resp.status_code == 200

    def test_list_evidence_with_date_filters(self, client: TestClient) -> None:
        resp = client.get(
            "/api/evidence/list",
            params={"since": "2025-01-01", "until": "2025-12-31"},
        )
        assert resp.status_code == 200

    def test_evidence_export_json(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/export", params={"format": "json"})
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json"

    def test_evidence_export_jsonl(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/export", params={"format": "jsonl"})
        assert resp.status_code == 200
        assert "ndjson" in resp.headers["content-type"]

    def test_evidence_export_invalid_format(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/export", params={"format": "csv"})
        assert resp.status_code == 400

    def test_evidence_batch_empty(self, client: TestClient) -> None:
        resp = client.get("/api/evidence/batch", params={"ids": ""})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["found"] == 0

    def test_evidence_batch_delete_empty(self, client: TestClient) -> None:
        resp = client.post(
            "/api/evidence/batch-delete",
            json={"evidence_ids": []},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_evidence_batch_delete_valid(self, client: TestClient) -> None:
        resp = client.post(
            "/api/evidence/batch-delete",
            json={"evidence_ids": ["nonexistent-id"]},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200

    def test_evidence_batch_delete_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/evidence/batch-delete",
            json={"evidence_ids": ["nonexistent-id"]},
        )
        assert resp.status_code == 403

    def test_evidence_text_ingest_success(self, client: TestClient) -> None:
        resp = client.post(
            "/api/evidence/text",
            json={"text": "Alice likes coffee", "source_type": "text"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "evidence_id" in data

    def test_evidence_text_ingest_empty_text(self, client: TestClient) -> None:
        resp = client.post(
            "/api/evidence/text",
            json={"text": "", "source_type": "text"},
        )
        assert resp.status_code == 422  # Pydantic validation: min_length=1

    def test_evidence_delete_requires_admin(self, client: TestClient) -> None:
        resp = client.delete("/api/evidence/nonexistent-id")
        assert resp.status_code == 403

    def test_evidence_delete_not_found(self, client: TestClient) -> None:
        resp = client.delete(
            "/api/evidence/nonexistent-id",
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Claims router
# ---------------------------------------------------------------------------


class TestClaimsRouter:
    def test_list_claims_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_add_claim_invalid_confidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims",
            json={
                "claim_type": "fact",
                "entity_key": "person:test",
                "content": "test",
                "evidence_id": "nonexistent",
                "confidence": 2.0,
            },
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_add_claim_missing_fields(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims",
            json={"claim_type": "fact"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_list_claims_with_pagination(self, client: TestClient) -> None:
        resp = client.get("/api/claims", params={"limit": 10, "offset": 0})
        assert resp.status_code == 200

    def test_list_claims_with_limit(self, client: TestClient) -> None:
        resp = client.get("/api/claims", params={"limit": 5})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_list_claims_with_state_filter(self, client: TestClient) -> None:
        resp = client.get("/api/claims", params={"state": "active"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_list_claims_with_entity_key_filter(self, client: TestClient) -> None:
        resp = client.get("/api/claims", params={"entity_key": "person:alice"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_list_claims_with_claim_type_filter(self, client: TestClient) -> None:
        resp = client.get("/api/claims", params={"claim_type": "fact"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_claim_stats_empty_db(self, client: TestClient) -> None:
        resp = client.get("/api/claims/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        # Stats structure should exist even with empty data
        assert "by_state" in data or "total" in data or len(data) > 0

    def test_flagged_claims_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims/flagged")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["claims"] == []

    def test_flagged_claims_with_limit(self, client: TestClient) -> None:
        resp = client.get("/api/claims/flagged", params={"limit": 10, "offset": 0})
        assert resp.status_code == 200

    def test_claims_search_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims/search", params={"q": "nonexistent"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_claims_audit_empty_db(self, client: TestClient) -> None:
        resp = client.get("/api/claims/audit")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["orphan_count"] == 0

    def test_claims_entities_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims/entities")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_claims_batch_empty(self, client: TestClient) -> None:
        resp = client.get("/api/claims/batch", params={"ids": ""})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["found"] == 0


# ---------------------------------------------------------------------------
# Claims batch-update-state
# ---------------------------------------------------------------------------


class TestClaimsBatchUpdateState:
    def test_batch_update_state_empty_ids(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-update-state",
            json={"claim_ids": [], "state": "active"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        # Empty list violates min_length=1, so 422
        assert resp.status_code == 422

    def test_batch_update_state_missing_state(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-update-state",
            json={"claim_ids": ["some-id"]},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_batch_update_state_invalid_state_value(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-update-state",
            json={"claim_ids": ["some-id"], "state": "INVALID_STATE"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_batch_update_state_valid_states(self, client: TestClient) -> None:
        """Each valid state value should be accepted (even if claim IDs don't exist)."""
        for state in ("active", "superseded", "flagged", "incorrect", "outdated"):
            resp = client.post(
                "/api/claims/batch-update-state",
                json={"claim_ids": ["nonexistent-id"], "state": state},
                headers={"X-Admin-Token": "test-admin-token"},
            )
            assert resp.status_code == 200, f"State '{state}' should be accepted"

    def test_batch_update_state_missing_body(self, client: TestClient) -> None:
        resp = client.post("/api/claims/batch-update-state", json={}, headers={"X-Admin-Token": "test-admin-token"})
        assert resp.status_code == 422

    def test_batch_update_state_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-update-state",
            json={"claim_ids": ["nonexistent-id"], "state": "active"},
        )
        assert resp.status_code == 403

    def test_batch_delete_empty_ids(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-delete",
            json={"claim_ids": []},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_batch_delete_valid(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-delete",
            json={"claim_ids": ["nonexistent-id"]},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200

    def test_batch_delete_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/claims/batch-delete",
            json={"claim_ids": ["nonexistent-id"]},
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Graph router
# ---------------------------------------------------------------------------


class TestGraphRouter:
    def test_neighbors_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/neighbors")
        assert resp.status_code == 422

    def test_explain_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/explain")
        assert resp.status_code == 422

    def test_conflicts_missing_claim_id(self, client: TestClient) -> None:
        resp = client.get("/api/graph/conflicts")
        assert resp.status_code == 422

    def test_paths_missing_params(self, client: TestClient) -> None:
        resp = client.get("/api/graph/paths")
        assert resp.status_code == 422

    def test_add_relation_invalid_type(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/relations",
            json={
                "source_claim_id": "a",
                "target_claim_id": "b",
                "relation_type": "INVALID",
            },
        )
        assert resp.status_code == 422

    def test_neighbors_nonexistent_claim(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/neighbors",
            params={"claim_id": "nonexistent"},
        )
        assert resp.status_code in (200, 404)
        if resp.status_code == 200:
            data = resp.json()
            assert data["success"] is True

    def test_explain_nonexistent_claim(self, client: TestClient) -> None:
        resp = client.get(
            "/api/graph/explain",
            params={"claim_id": "nonexistent"},
        )
        assert resp.status_code in (200, 404)

    def test_graph_stats_empty_db(self, client: TestClient) -> None:
        resp = client.get("/api/graph/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_relations"] == 0
        assert data["by_type"] == {}
        assert data["orphan_claims"] == 0

    def test_graph_audit_empty_db(self, client: TestClient) -> None:
        resp = client.get("/api/graph/audit")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_relations"] == 0
        assert data["low_confidence_count"] == 0
        assert data["contradictions_count"] == 0
        assert data["no_evidence_count"] == 0


# ---------------------------------------------------------------------------
# DB backup / restore router
# ---------------------------------------------------------------------------


class TestDBRouter:
    def test_backup_creates_file(self, client: TestClient) -> None:
        resp = client.post(
            "/api/db/backup",
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "backup_path" in data
        assert data["backup_size"] > 0

    def test_restore_missing_backup(self, client: TestClient) -> None:
        from openeternal.infrastructure.paths import get_data_dir

        backups_dir = get_data_dir() / "exports" / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        missing_path = str(backups_dir / "nonexistent_backup.db")
        resp = client.post(
            "/api/db/restore",
            json={"backup_path": missing_path, "confirm": "RESTORE"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404

    def test_restore_invalid_body(self, client: TestClient) -> None:
        resp = client.post(
            "/api/db/restore",
            json={},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_backup_then_restore_roundtrip(self, client: TestClient) -> None:
        # Create backup
        resp = client.post(
            "/api/db/backup",
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        backup_path = resp.json()["backup_path"]

        unconfirmed = client.post(
            "/api/db/restore",
            json={"backup_path": backup_path},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert unconfirmed.status_code == 422

        # Restore from backup
        resp = client.post(
            "/api/db/restore",
            json={"backup_path": backup_path, "confirm": "RESTORE"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "Restored" in data["message"]
        assert data["safety_backup_path"]

        from openeternal.infrastructure.db.connection import open_session

        session = open_session(readonly=True)
        try:
            rows = session.execute(
                text(
                    "SELECT source, status FROM operation_log "
                    "WHERE command_group = 'db' AND command_name = 'restore'"
                )
            ).fetchall()
        finally:
            session.close()
        assert rows == [("web", "success")]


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
# Memory router
# ---------------------------------------------------------------------------


class TestMemoryRouter:
    def test_memory_stats_empty_db(self, client: TestClient) -> None:
        resp = client.get("/api/memory/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["total_claims"] == 0
        assert data["by_level"] == {}
        assert data["by_state"] == {}

    def test_memory_list_empty(self, client: TestClient) -> None:
        resp = client.get("/api/memory/list", params={"level": "working"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_memory_list_invalid_level(self, client: TestClient) -> None:
        resp = client.get("/api/memory/list", params={"level": "invalid"})
        assert resp.status_code == 400

    def test_memory_list_all_levels(self, client: TestClient) -> None:
        for level in ("session", "working", "long_term"):
            resp = client.get("/api/memory/list", params={"level": level})
            assert resp.status_code == 200, f"Level '{level}' should be accepted"

    def test_memory_transitions_empty(self, client: TestClient) -> None:
        resp = client.get("/api/memory/transitions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0
        assert data["transitions"] == []

    def test_memory_candidates_missing_action(self, client: TestClient) -> None:
        resp = client.get("/api/memory/candidates")
        assert resp.status_code == 422

    def test_memory_candidates_invalid_action(self, client: TestClient) -> None:
        resp = client.get(
            "/api/memory/candidates",
            params={"action": "invalid"},
        )
        assert resp.status_code == 400

    def test_memory_candidates_promote(self, client: TestClient) -> None:
        resp = client.get(
            "/api/memory/candidates",
            params={"action": "promote"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["action"] == "promote"

    def test_memory_candidates_demote(self, client: TestClient) -> None:
        resp = client.get(
            "/api/memory/candidates",
            params={"action": "demote"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["action"] == "demote"

    def test_memory_inspect_nonexistent_claim(self, client: TestClient) -> None:
        resp = client.get("/api/memory/inspect/nonexistent-id")
        assert resp.status_code == 404

    def test_memory_promote_nonexistent_claim(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/promote",
            json={"claim_id": "nonexistent-id"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404

    def test_memory_demote_nonexistent_claim(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/demote",
            json={"claim_id": "nonexistent-id"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 404

    def test_memory_cleanup_session(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/cleanup",
            json={"level": "session"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["action"] == "cleanup"

    def test_memory_cleanup_invalid_level(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/cleanup",
            json={"level": "invalid"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 400

    def test_memory_cleanup_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/cleanup",
            json={"level": "session"},
        )
        assert resp.status_code == 403

    def test_memory_dream_dry_run(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/dream",
            json={"dry_run": True},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["dry_run"] is True

    def test_memory_dream_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/memory/dream",
            json={"dry_run": True},
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Graph prune dry_run
# ---------------------------------------------------------------------------


class TestGraphPruneDryRun:
    def test_prune_dry_run_default(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={"min_confidence": 0.5},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["action"] == "prune"

    def test_prune_requires_admin(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={"min_confidence": 0.5},
        )
        assert resp.status_code == 403

    def test_prune_missing_min_confidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_prune_invalid_min_confidence(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={"min_confidence": 1.5},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_prune_dry_run_true(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={"min_confidence": 0.5, "dry_run": True},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["pruned_count"] == 0

    def test_prune_dry_run_false(self, client: TestClient) -> None:
        resp = client.post(
            "/api/graph/prune",
            json={"min_confidence": 0.5, "dry_run": False},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["pruned_count"] == 0


# ---------------------------------------------------------------------------
# Extraction prompt_profile validation
# ---------------------------------------------------------------------------


class TestExtractionPromptProfileValidation:
    def test_extract_default_profile_accepted(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        # Should not be 422 (validation error) -- may fail on gateway but not validation
        assert resp.status_code != 422

    def test_extract_person_targeted_profile_accepted(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={"prompt_profile": "person_targeted"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code != 422

    def test_extract_invalid_profile_rejected(self, client: TestClient) -> None:
        resp = client.post(
            "/api/extract",
            json={"prompt_profile": "invalid_profile"},
            headers={"X-Admin-Token": "test-admin-token"},
        )
        assert resp.status_code == 422

    def test_extract_extract_requires_admin(self, client: TestClient) -> None:
        resp = client.post("/api/extract", json={})
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Identity list_persons read-only context
# ---------------------------------------------------------------------------


class TestIdentityListPersonsReadOnly:
    def test_list_persons_empty(self, client: TestClient) -> None:
        resp = client.get("/api/identity/persons")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["count"] == 0

    def test_list_persons_returns_structure(self, client: TestClient) -> None:
        resp = client.get("/api/identity/persons")
        assert resp.status_code == 200
        data = resp.json()
        assert "count" in data
        assert "persons" in data
        assert isinstance(data["persons"], list)
