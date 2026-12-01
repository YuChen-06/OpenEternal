"""Tests for the file upload API endpoints.

Covers:
  - POST /api/upload with valid file
  - POST /api/upload with empty file (400)
  - POST /api/upload with no filename (400)
  - POST /api/upload with oversized file (413)
  - GET  /api/files/{name} serves uploaded file
  - GET  /api/files/{name} path traversal blocked (404)
"""

from __future__ import annotations

import io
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
def _reset_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = str(tmp_path / "test.db")
    prepare_database(db_path)
    monkeypatch.setenv("OPENETERNAL_DB_PATH", db_path)
    monkeypatch.setenv("OPENETERNAL_ADMIN_TOKEN", "test-admin-token")
    monkeypatch.setenv("OPENETERNAL_ENV", "development")
    # Ensure uploads dir points to tmp_path
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    yield
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# POST /api/upload — valid file
# ---------------------------------------------------------------------------


class TestUploadValid:
    def test_upload_text_file(self, client: TestClient) -> None:
        """Upload a valid .txt file."""
        content = b"Hello, this is a test file."
        resp = client.post(
            "/api/upload",
            files={"file": ("test.txt", io.BytesIO(content), "text/plain")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["filename"] == "test.txt"
        assert data["size"] == len(content)
        assert data["mime_type"] == "text/plain"
        assert data["url"].startswith("/api/files/")
        assert "id" in data
        assert "stored_name" in data

    def test_upload_markdown_file(self, client: TestClient) -> None:
        """Upload a valid .md file."""
        content = b"# Title\nSome markdown content."
        resp = client.post(
            "/api/upload",
            files={"file": ("readme.md", io.BytesIO(content), "text/markdown")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["mime_type"] == "text/markdown"

    def test_upload_png_image(self, client: TestClient) -> None:
        """Upload a valid .png file."""
        # Minimal PNG: 1x1 pixel
        content = (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx"
            b"\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N"
            b"\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        resp = client.post(
            "/api/upload",
            files={"file": ("image.png", io.BytesIO(content), "image/png")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["mime_type"] == "image/png"


# ---------------------------------------------------------------------------
# POST /api/upload — empty file (400)
# ---------------------------------------------------------------------------


class TestUploadEmptyFile:
    def test_empty_file_returns_400(self, client: TestClient) -> None:
        resp = client.post(
            "/api/upload",
            files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")},
        )
        assert resp.status_code == 400
        data = resp.json()
        error_msg = data.get("error", data.get("detail", ""))
        assert "empty" in error_msg.lower() or "Empty" in error_msg


# ---------------------------------------------------------------------------
# POST /api/upload — no filename (400)
# ---------------------------------------------------------------------------


class TestUploadNoFilename:
    def test_no_filename_returns_error(self, client: TestClient) -> None:
        """Upload with empty filename should return 400 or 422."""
        resp = client.post(
            "/api/upload",
            files={"file": ("", io.BytesIO(b"some content"), "text/plain")},
        )
        assert resp.status_code in (400, 422)


# ---------------------------------------------------------------------------
# POST /api/upload — oversized file (413)
# ---------------------------------------------------------------------------


class TestUploadOversized:
    def test_oversized_file_returns_413(self, client: TestClient) -> None:
        """File exceeding 10 MB limit should return 413."""
        # Create content just over 10 MB
        size = 10 * 1024 * 1024 + 1
        content = b"x" * size
        resp = client.post(
            "/api/upload",
            files={"file": ("big.txt", io.BytesIO(content), "text/plain")},
        )
        assert resp.status_code == 413
        data = resp.json()
        error_msg = data.get("error", data.get("detail", ""))
        assert "too large" in error_msg.lower() or "large" in error_msg.lower()


# ---------------------------------------------------------------------------
# GET /api/files/{name} — serves uploaded file
# ---------------------------------------------------------------------------


class TestServeFile:
    def test_serve_uploaded_file(self, client: TestClient) -> None:
        """Upload a file, then retrieve it via /api/files/{stored_name}."""
        content = b"file content for serving test"
        upload_resp = client.post(
            "/api/upload",
            files={"file": ("serve-test.txt", io.BytesIO(content), "text/plain")},
        )
        assert upload_resp.status_code == 200
        stored_name = upload_resp.json()["stored_name"]

        resp = client.get(f"/api/files/{stored_name}")
        assert resp.status_code == 200
        assert resp.content == content

    def test_nonexistent_file_returns_404(self, client: TestClient) -> None:
        resp = client.get("/api/files/nonexistent-file.txt")
        assert resp.status_code == 404

    def test_path_traversal_blocked(self, client: TestClient) -> None:
        """Path traversal attempt should be blocked."""
        resp = client.get("/api/files/../../etc/passwd")
        assert resp.status_code in (404, 400)


# ---------------------------------------------------------------------------
# POST /api/upload — unsupported extension
# ---------------------------------------------------------------------------


class TestUploadUnsupportedType:
    def test_unsupported_extension_returns_400(self, client: TestClient) -> None:
        resp = client.post(
            "/api/upload",
            files={"file": ("malware.exe", io.BytesIO(b"MZ\x90\x00"), "application/octet-stream")},
        )
        assert resp.status_code == 400
        data = resp.json()
        error_msg = data.get("error", data.get("detail", ""))
        assert "unsupported" in error_msg.lower() or "Unsupported" in error_msg
