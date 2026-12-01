"""Tests for the logs API endpoints."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from web.server.main import app


@pytest.fixture(autouse=True)
def _set_dev_env(monkeypatch: pytest.MonkeyPatch):
    """Set dev mode for all log tests."""
    monkeypatch.setenv("OPENETERNAL_ENV", "development")
    yield


@pytest.fixture()
def client() -> TestClient:
    """Create a test client with admin auth."""
    return TestClient(app, headers={"Authorization": "Bearer test-token", "X-Admin-Token": "admin-token"})


@pytest.fixture()
def log_dir(tmp_path: Path) -> Path:
    """Create a temporary log directory with sample logs."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    # Create a sample log file
    log_file = log_dir / "openeternal-2026-06-25.log"
    log_file.write_text(
        "2026-06-25 10:00:00.000 | INFO     | test:func:1 | Test message 1\n"
        "2026-06-25 10:00:01.000 | WARNING  | test:func:2 | Test warning\n"
        "2026-06-25 10:00:02.000 | ERROR    | test:func:3 | Test error\n"
        "2026-06-25 10:00:03.000 | INFO     | test:func:4 | Test message 2\n"
        "2026-06-25 10:00:04.000 | DEBUG    | test:func:5 | Test debug\n",
        encoding="utf-8",
    )

    return log_dir


class TestReadLogs:
    """Tests for GET /api/logs."""

    def test_read_logs_returns_lines(self, client: TestClient, log_dir: Path) -> None:
        """Test that read_logs returns the last N lines."""
        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.get("/api/logs?limit=3")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert len(data["lines"]) == 3
        # total is the number of lines read (before limiting), not the file total
        assert data["total"] >= 3

    def test_read_logs_with_level_filter(self, client: TestClient, log_dir: Path) -> None:
        """Test that read_logs filters by level."""
        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.get("/api/logs?level=ERROR")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert len(data["lines"]) == 1
        assert "Test error" in data["lines"][0]

    def test_read_logs_invalid_level(self, client: TestClient) -> None:
        """Test that read_logs rejects invalid level."""
        response = client.get("/api/logs?level=INVALID")
        assert response.status_code == 400

    def test_read_logs_no_log_file(self, client: TestClient, tmp_path: Path) -> None:
        """Test that read_logs handles missing log file."""
        empty_dir = tmp_path / "empty_logs"
        empty_dir.mkdir()
        with patch("web.server.routers.logs._get_log_dir", return_value=empty_dir):
            response = client.get("/api/logs")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["lines"] == []


class TestListLogFiles:
    """Tests for GET /api/logs/list."""

    def test_list_log_files(self, client: TestClient, log_dir: Path) -> None:
        """Test that list_log_files returns file metadata."""
        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.get("/api/logs/list")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert len(data["files"]) == 1
        assert data["files"][0]["name"] == "openeternal-2026-06-25.log"
        assert data["files"][0]["size_bytes"] > 0

    def test_list_log_files_empty_dir(self, client: TestClient, tmp_path: Path) -> None:
        """Test that list_log_files handles empty log directory."""
        empty_dir = tmp_path / "empty_logs"
        empty_dir.mkdir()
        with patch("web.server.routers.logs._get_log_dir", return_value=empty_dir):
            response = client.get("/api/logs/list")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["files"] == []


class TestClearCurrentLog:
    """Tests for POST /api/logs/clear."""

    def test_clear_current_log(self, client: TestClient, log_dir: Path) -> None:
        """Test that clear_current_log truncates the log file."""
        log_file = log_dir / "openeternal-2026-06-25.log"
        assert log_file.stat().st_size > 0

        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.post("/api/logs/clear")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "Cleared" in data["message"]

    def test_clear_current_log_no_file(self, client: TestClient, tmp_path: Path) -> None:
        """Test that clear_current_log handles missing log file."""
        empty_dir = tmp_path / "empty_logs"
        empty_dir.mkdir()
        with patch("web.server.routers.logs._get_log_dir", return_value=empty_dir):
            response = client.post("/api/logs/clear")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "No log file" in data["message"]


class TestDeleteLogFile:
    """Tests for DELETE /api/logs/{filename}."""

    def test_delete_log_file(self, client: TestClient, log_dir: Path) -> None:
        """Test that delete_log_file removes the file."""
        log_file = log_dir / "openeternal-2026-06-25.log"
        assert log_file.exists()

        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.delete("/api/logs/openeternal-2026-06-25.log")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert not log_file.exists()

    def test_delete_log_file_not_found(self, client: TestClient, log_dir: Path) -> None:
        """Test that delete_log_file returns 404 for missing file."""
        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.delete("/api/logs/nonexistent.log")
        assert response.status_code == 404

    def test_delete_log_file_path_traversal(self, client: TestClient, log_dir: Path) -> None:
        """Test that delete_log_file rejects path traversal."""
        with patch("web.server.routers.logs._get_log_dir", return_value=log_dir):
            response = client.delete("/api/logs/..%2F..%2Fetc%2Fpasswd")
        # Path traversal should be rejected (403) or not found (404)
        # or method not allowed (405) if the path doesn't match the route
        assert response.status_code in (403, 404, 405)


class TestTailFile:
    """Tests for the tail_file utility function."""

    def test_tail_file_returns_last_n_lines(self, tmp_path: Path) -> None:
        """Test that tail_file returns the last N lines."""
        from web.server.routers.logs import tail_file

        log_file = tmp_path / "test.log"
        log_file.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")

        result = tail_file(log_file, 3)
        assert len(result) == 3
        assert result == ["line3", "line4", "line5"]

    def test_tail_file_empty_file(self, tmp_path: Path) -> None:
        """Test that tail_file handles empty file."""
        from web.server.routers.logs import tail_file

        log_file = tmp_path / "empty.log"
        log_file.write_text("", encoding="utf-8")

        result = tail_file(log_file, 10)
        assert result == []

    def test_tail_file_nonexistent_file(self, tmp_path: Path) -> None:
        """Test that tail_file handles nonexistent file."""
        from web.server.routers.logs import tail_file

        log_file = tmp_path / "nonexistent.log"

        result = tail_file(log_file, 10)
        assert result == []
