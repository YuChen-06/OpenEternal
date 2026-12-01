from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.server.spa_static import SPAStaticFiles


def _client(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<html>OpenEternal</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    app = FastAPI()
    app.mount("/", SPAStaticFiles(directory=tmp_path, html=True), name="static")
    return TestClient(app)


def test_spa_route_falls_back_to_index(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/persons")

    assert response.status_code == 200
    assert "OpenEternal" in response.text


def test_nested_spa_route_falls_back_to_index(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/person/Alice")

    assert response.status_code == 200
    assert "OpenEternal" in response.text


def test_missing_asset_and_api_path_remain_404(tmp_path: Path) -> None:
    client = _client(tmp_path)

    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/api/missing").status_code == 404
    assert client.get("/etc/passwd").status_code == 404
