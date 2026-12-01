"""Tests for the Conversations API layer."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

try:
    from fastapi.testclient import TestClient

    _HAS_FASTAPI = True
except ModuleNotFoundError:
    _HAS_FASTAPI = False

from openeternal.infrastructure.db.connection import prepare_database, reset_db_runtime
from web.server.deps import _chat_service

pytestmark = pytest.mark.skipif(not _HAS_FASTAPI, reason="fastapi not installed")

if _HAS_FASTAPI:
    from web.server.main import app


@pytest.fixture(autouse=True)
def _reset_runtime(tmp_path: Path):
    db_path = str(tmp_path / "test.db")
    prepare_database(db_path)
    os.environ["OPENETERNAL_DB_PATH"] = db_path
    os.environ["OPENETERNAL_ENV"] = "development"
    yield
    os.environ.pop("OPENETERNAL_DB_PATH", None)
    os.environ.pop("OPENETERNAL_ENV", None)
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


class TestListConversations:
    def test_empty_list(self, client: TestClient) -> None:
        resp = client.get("/api/conversations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["conversations"] == []

    def test_returns_created(self, client: TestClient) -> None:
        client.post("/api/conversations", json={"title": "test"})
        resp = client.get("/api/conversations")
        assert len(resp.json()["conversations"]) == 1


class TestCreateConversation:
    def test_creates_basic(self, client: TestClient) -> None:
        resp = client.post("/api/conversations", json={"title": "hello"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        conv = data["conversation"]
        assert conv["title"] == "hello"
        assert conv["person_key"] is None
        assert conv["memory_mode"] == "manual"

    def test_creates_with_person_key(self, client: TestClient) -> None:
        resp = client.post("/api/conversations", json={
            "title": "mom chat", "person_key": "person:mom",
        })
        assert resp.json()["conversation"]["person_key"] == "person:mom"

    def test_validates_empty_title(self, client: TestClient) -> None:
        resp = client.post("/api/conversations", json={"title": ""})
        assert resp.status_code == 422


class TestGetConversation:
    def test_returns_with_messages(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]
        resp = client.get(f"/api/conversations/{conv_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversation"]["id"] == conv_id
        assert data["messages"] == []

    def test_404_for_missing(self, client: TestClient) -> None:
        resp = client.get("/api/conversations/nonexistent")
        assert resp.status_code == 404


class TestDeleteConversation:
    def test_deletes_existing(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]
        resp = client.delete(f"/api/conversations/{conv_id}")
        assert resp.status_code == 200
        assert resp.json()["success"] is True
        # Verify gone
        resp = client.get(f"/api/conversations/{conv_id}")
        assert resp.status_code == 404

    def test_404_for_missing(self, client: TestClient) -> None:
        resp = client.delete("/api/conversations/nonexistent")
        assert resp.status_code == 404


class TestUpdateConversation:
    def test_updates_title(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "old"})
        conv_id = create.json()["conversation"]["id"]
        resp = client.patch(f"/api/conversations/{conv_id}", json={"title": "new"})
        assert resp.status_code == 200
        assert resp.json()["conversation"]["title"] == "new"

    def test_updates_memory_mode(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]
        resp = client.patch(f"/api/conversations/{conv_id}", json={"memory_mode": "auto"})
        assert resp.json()["conversation"]["memory_mode"] == "auto"

    def test_404_for_missing(self, client: TestClient) -> None:
        resp = client.patch("/api/conversations/nonexistent", json={"title": "x"})
        assert resp.status_code == 404


class TestSendMessage:
    def _override_chat_service(self, mock_service: MagicMock):
        """Override the DI-provided ChatService via FastAPI dependency_overrides."""
        app.dependency_overrides[_chat_service] = lambda: mock_service
        return mock_service

    def _clear_overrides(self):
        app.dependency_overrides.pop(_chat_service, None)

    def test_sends_and_returns_response(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]

        mock_result = AsyncMock()
        mock_result.message_id = "msg_1"
        mock_result.content = "你好！"
        mock_result.tool_calls_made = []

        mock_svc = MagicMock()
        mock_svc.send_message = AsyncMock(return_value=mock_result)

        try:
            self._override_chat_service(mock_svc)
            resp = client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "你好"},
            )
        finally:
            self._clear_overrides()

        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["content"] == "你好！"

    def test_404_for_missing_conversation(self, client: TestClient) -> None:
        mock_svc = MagicMock()
        mock_svc.send_message = AsyncMock(side_effect=ValueError("not found"))

        try:
            self._override_chat_service(mock_svc)
            resp = client.post(
                "/api/conversations/nonexistent/messages",
                json={"content": "hello"},
            )
        finally:
            self._clear_overrides()
        assert resp.status_code == 404

    def test_validates_empty_content(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]
        mock_svc = MagicMock()
        mock_svc.send_message = AsyncMock()
        try:
            self._override_chat_service(mock_svc)
            resp = client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": ""},
            )
        finally:
            self._clear_overrides()
        assert resp.status_code == 422


class TestGetMessages:
    def test_returns_messages(self, client: TestClient) -> None:
        create = client.post("/api/conversations", json={"title": "test"})
        conv_id = create.json()["conversation"]["id"]
        resp = client.get(f"/api/conversations/{conv_id}/messages")
        assert resp.status_code == 200
        assert resp.json()["messages"] == []

    def test_404_for_missing(self, client: TestClient) -> None:
        resp = client.get("/api/conversations/nonexistent/messages")
        assert resp.status_code == 404
