"""Tests for web.server.auth — API key authentication."""

from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from web.server.auth import get_api_key, require_auth


@pytest.fixture()
def app_with_auth():
    """Create a minimal FastAPI app with the auth dependency."""
    _app = FastAPI()

    @_app.get("/protected", dependencies=[Depends(require_auth)])
    def protected():
        return {"ok": True}

    return _app


@pytest.fixture()
def client(app_with_auth):
    return TestClient(app_with_auth, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _set_api_key(monkeypatch):
    """Ensure a known API key is available for all tests."""
    monkeypatch.setenv("OPENETERNAL_API_KEY", "test-secret-key-123")
    monkeypatch.setenv("OPENETERNAL_ENV", "production")
    # Reset cached key so each test picks up the env
    import web.server.auth as auth_mod

    auth_mod._API_KEY = None
    yield
    auth_mod._API_KEY = None


class TestValidToken:
    def test_valid_bearer_token(self, client):
        resp = client.get(
            "/protected",
            headers={"Authorization": "Bearer test-secret-key-123"},
        )
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


class TestMissingToken:
    def test_no_auth_header(self, client):
        resp = client.get("/protected")
        assert resp.status_code == 401
        body = resp.json()
        assert "Missing Authorization" in body["detail"]


class TestWrongToken:
    def test_wrong_bearer_token(self, client):
        resp = client.get(
            "/protected",
            headers={"Authorization": "Bearer wrong-key"},
        )
        assert resp.status_code == 401
        body = resp.json()
        assert "Invalid API key" in body["detail"]

    def test_wrong_scheme(self, client):
        resp = client.get(
            "/protected",
            headers={"Authorization": "Basic dXNlcjpwYXNz"},
        )
        assert resp.status_code == 401


class TestDevModeBypass:
    def test_dev_mode_skips_auth(self, client, monkeypatch):
        monkeypatch.setenv("OPENETERNAL_ENV", "development")
        resp = client.get("/protected")
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}

    def test_dev_mode_no_header_needed(self, client, monkeypatch):
        monkeypatch.setenv("OPENETERNAL_ENV", "development")
        resp = client.get("/protected", headers={"Authorization": "Bearer garbage"})
        assert resp.status_code == 200


class TestApiKeyGeneration:
    def test_generates_key_when_not_set(self, monkeypatch):
        monkeypatch.delenv("OPENETERNAL_API_KEY", raising=False)
        import web.server.auth as auth_mod

        auth_mod._API_KEY = None
        key = get_api_key()
        assert len(key) > 20
        # Should be stable within the same process
        assert get_api_key() == key
        auth_mod._API_KEY = None
