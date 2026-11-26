"""Testes da API mínima (endpoints /api/health e /api/status)."""

from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings


def _client(tmp_path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data")
    return TestClient(create_app(settings))


def test_health_ok(tmp_path):
    response = _client(tmp_path).get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_status_dirs_created(tmp_path):
    response = _client(tmp_path).get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body["dirs_ready"] is True
    assert body["db_exists"] is False
