"""Tests for core server health and info endpoints."""

from fastapi.testclient import TestClient

from parsa_core.app import create_app


def test_health_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "PARSA AI"
    assert data["version"] == "0.1.0"


def test_platform_info_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/info")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "PARSA AI"
    assert isinstance(data["loaded_packs"], list)
