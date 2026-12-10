"""Tests for core server health, info, and mobile network discovery endpoints."""

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import settings


def test_health_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "PARSA AI"
    assert data["version"] == settings.version


def test_platform_info_and_network_endpoints() -> None:
    client = TestClient(create_app())
    info = client.get("/api/v1/info").json()
    assert info["name"] == "PARSA AI"
    assert isinstance(info["loaded_packs"], list)

    net = client.get("/api/v1/system/network").json()
    assert net["local_url"] == f"http://127.0.0.1:{settings.port}"
    assert isinstance(net["mobile_urls"], list)
