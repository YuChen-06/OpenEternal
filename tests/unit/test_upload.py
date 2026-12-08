"""Tests for the file upload API endpoints.

Covers:
  - POST /api/upload with valid file
  - POST /api/upload with empty file (400)
  - POST /api/upload with no filename (400)
  - POST /api/upload with oversized file (413)
  - GET  /api/files/{name} serves uploaded file
  - GET  /api/files/{name} requires authentication and rejects symlinks
"""

from __future__ import annotations

import io
import logging
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

try:
    from fastapi.testclient import TestClient

    _HAS_FASTAPI = True
except ModuleNotFoundError:
    _HAS_FASTAPI = False

from openeternal.infrastructure.db.connection import prepare_database, reset_db_runtime

pytestmark = pytest.mark.skipif(not _HAS_FASTAPI, reason="fastapi not installed")

if _HAS_FASTAPI:
    from loguru import logger
    from starlette import formparsers

    from openeternal.infrastructure.paths import get_uploads_dir
    from web.server import auth
    from web.server.main import app
    from web.server.routers import upload

_AUTH_HEADERS = {"Authorization": "Bearer upload-fixture-token"}


@pytest.fixture(autouse=True)
def _reset_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = str(tmp_path / "test.db")
    prepare_database(db_path)
    monkeypatch.setenv("OPENETERNAL_DB_PATH", db_path)
    monkeypatch.setenv("OPENETERNAL_ADMIN_TOKEN", "test-admin-token")
    monkeypatch.setenv("OPENETERNAL_ENV", "production")
    monkeypatch.setattr(auth, "_API_KEY", "upload-fixture-token")
    # Ensure uploads dir points to tmp_path
    monkeypatch.setenv("OPENETERNAL_DATA_DIR", str(tmp_path / "data"))
    yield
    reset_db_runtime()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, headers=_AUTH_HEADERS, raise_server_exceptions=False)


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
        assert "test" not in data["stored_name"]
        assert data["url"] == f"/api/files/{data['stored_name']}"
        assert resp.headers["Cache-Control"] == "private, no-store"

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
    @pytest.mark.parametrize(("size", "status"), [(127, 200), (128, 200), (129, 413)])
    def test_accepts_exact_byte_limit(self, client: TestClient, monkeypatch, size, status) -> None:
        monkeypatch.setattr(upload, "_MAX_FILE_SIZE", 128)
        resp = client.post(
            "/api/upload",
            files={"file": ("fixture.txt", b"x" * size)},
        )
        assert resp.status_code == status
        if status == 200:
            assert (get_uploads_dir() / resp.json()["stored_name"]).stat().st_size == size
        else:
            assert list(get_uploads_dir().iterdir()) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("oversized", [True, False])
    async def test_rejected_stream_closes_spooled_files(self, monkeypatch, oversized) -> None:
        monkeypatch.setattr(upload, "_MAX_FILE_SIZE", 128)
        monkeypatch.setattr(upload, "_MULTIPART_OVERHEAD", 128)
        monkeypatch.setattr(formparsers.MultiPartParser, "spool_max_size", 16)
        spools = []
        spool_factory = formparsers.SpooledTemporaryFile

        def track_spool(*args, **kwargs):
            spool = spool_factory(*args, **kwargs)
            spools.append(spool)
            return spool

        monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_spool)
        finished = False

        async def body() -> AsyncIterator[bytes]:
            nonlocal finished
            yield b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="fixture.txt"\r\n\r\n'
            yield b"x" * 128
            if oversized:
                yield b"x" * 128
            finished = True

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            resp = await client.post(
                "/api/upload",
                content=body(),
                headers={**_AUTH_HEADERS, "Content-Type": "multipart/form-data; boundary=fixture"},
            )

        assert resp.status_code == (413 if oversized else 400)
        assert finished is not oversized
        assert len(spools) == 1 and spools[0].closed
        assert list(get_uploads_dir().iterdir()) == []

    def test_write_failure_removes_partial_file_and_redacts_error(
        self, client: TestClient, monkeypatch,
    ) -> None:
        def fail_copy(_source, partial, length):
            partial.write(b"partial fixture")
            raise OSError("synthetic filesystem exception for private-fixture.txt")

        monkeypatch.setattr(upload.shutil, "copyfileobj", fail_copy)
        messages = []
        sink = logger.add(messages.append)
        try:
            resp = client.post("/api/upload", files={"file": ("private-fixture.txt", b"fixture")})
        finally:
            logger.remove(sink)

        assert resp.status_code == 500
        assert resp.json()["error"] == "Failed to save file"
        assert list(get_uploads_dir().iterdir()) == []
        assert "Failed to save uploaded file" in "".join(messages)
        assert "private-fixture.txt" not in "".join(messages)
        assert "synthetic filesystem exception" not in "".join(messages)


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

    def test_symlink_blocked(self, client: TestClient, tmp_path: Path) -> None:
        target = tmp_path / "fixture.txt"
        target.write_text("private fixture", encoding="utf-8")
        stored_name = "a" * 32 + ".txt"
        link = get_uploads_dir() / stored_name
        try:
            link.symlink_to(target)
        except OSError:
            pytest.skip("symlinks unavailable")
        assert client.get(f"/api/files/{stored_name}").status_code == 404

    def test_legacy_reference_preserves_content_and_redacts_filename(self, client, caplog) -> None:
        stored_name = "a" * 32 + "_private-fixture.txt"
        (get_uploads_dir() / stored_name).write_bytes(b"private fixture")
        messages = []
        sink = logger.add(messages.append)
        try:
            resp = client.get(f"/api/files/{stored_name}")
        finally:
            logger.remove(sink)

        with caplog.at_level(logging.INFO, logger="uvicorn.access"):
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', "127.0.0.1", "GET", f"/api/files/{stored_name}", "1.1", 200,
            )

        assert resp.status_code == 200
        assert resp.content == b"private fixture"
        assert resp.headers["Content-Disposition"] == 'attachment; filename="attachment.txt"'
        assert resp.headers["Cache-Control"] == "private, no-store"
        assert "/api/files/{filename}" in caplog.text
        assert "private-fixture.txt" not in caplog.text + "".join(messages)

    @pytest.mark.parametrize("environment", ["development", "production"])
    def test_file_routes_fail_closed(self, client, monkeypatch, environment) -> None:
        monkeypatch.setenv("OPENETERNAL_ENV", environment)
        stored_name = "a" * 32 + "_private-fixture.txt"
        (get_uploads_dir() / stored_name).write_bytes(b"private fixture")
        anonymous = TestClient(app)
        for headers in ({}, {"Authorization": "Bearer wrong-fixture-token"}):
            responses = (
                anonymous.get(f"/api/files/{stored_name}", headers=headers),
                anonymous.post("/api/upload", headers=headers),
            )
            for resp in responses:
                assert resp.status_code == 401
                assert resp.headers["WWW-Authenticate"] == "Bearer"
                assert resp.headers["Cache-Control"] == "private, no-store"
                assert b"private-fixture" not in resp.content

        assert client.get(f"/api/files/{stored_name}").status_code == 200
        assert client.post("/api/upload", files={"file": ("fixture.txt", b"fixture")}).status_code == 200


# ---------------------------------------------------------------------------
# POST /api/upload — unsupported extension
# ---------------------------------------------------------------------------


class TestUploadUnsupportedType:
    def test_unsupported_extension_returns_400(self, client: TestClient) -> None:
        resp = client.post(
            "/api/upload",
            files={"file": ("example.private-extension", b"fixture")},
        )
        assert resp.status_code == 400
        data = resp.json()
        error_msg = data.get("error", data.get("detail", ""))
        assert error_msg == "Unsupported file type"


def test_upload_ingest_failure_redacts_exception(client: TestClient) -> None:
    upload_resp = client.post("/api/upload", files={"file": ("fixture.txt", b"\xff")})
    path = get_uploads_dir() / upload_resp.json()["stored_name"]
    resp = client.post(
        "/api/ingest",
        json={"file_path": str(path)},
        headers={"X-Admin-Token": "test-admin-token"},
    )
    assert resp.status_code == 500
    assert resp.json()["error"] == "Ingest failed"
