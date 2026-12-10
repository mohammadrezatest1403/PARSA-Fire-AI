"""Tests for hardware detection module and endpoint."""

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.hardware import detect_hardware


def test_detect_hardware_returns_valid_profile() -> None:
    profile = detect_hardware()
    assert profile.os_name != ""
    assert profile.cpu.logical_cores >= 1
    assert profile.memory.total_gb > 0
    assert profile.recommended_device in {"cpu", "cuda"}


def test_hardware_endpoint() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/system/hardware")
    assert response.status_code == 200
    data = response.json()
    assert data["cpu"]["logical_cores"] >= 1
    assert data["memory"]["total_gb"] > 0
    assert "gpu" in data
    assert data["recommended_device"] in {"cpu", "cuda"}
