"""Tests for model manager registry, hashing, and API endpoint."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings
from parsa_core.model_manager import ModelManager, ModelSpec, compute_sha256


def test_model_registration_and_verification(tmp_path: Path) -> None:
    manager = ModelManager(models_dir=tmp_path)
    model_file = tmp_path / "pack_fire_smoke" / "dummy.onnx"
    model_file.parent.mkdir(parents=True, exist_ok=True)
    model_file.write_bytes(b"parsa-ai-test-model")

    expected_hash = compute_sha256(model_file)
    spec = ModelSpec(
        model_id="dummy-detector",
        filename="dummy.onnx",
        pack_id="pack_fire_smoke",
        sha256=expected_hash,
    )
    manager.register(spec)

    status = manager.get_status("dummy-detector")
    assert status.installed is True
    assert status.verified is True


def test_model_hash_mismatch(tmp_path: Path) -> None:
    manager = ModelManager(models_dir=tmp_path)
    model_file = tmp_path / "core" / "corrupt.onnx"
    model_file.parent.mkdir(parents=True, exist_ok=True)
    model_file.write_bytes(b"corrupted-data")

    manager.register(
        ModelSpec(
            model_id="corrupt-model",
            filename="corrupt.onnx",
            sha256="0" * 64,
        )
    )
    status = manager.get_status("corrupt-model")
    assert status.installed is True
    assert status.verified is False


def test_system_models_endpoint(tmp_path: Path) -> None:
    empty_packs = tmp_path / "empty_packs"
    empty_packs.mkdir()
    cfg = Settings(models_dir=str(tmp_path / "models"), packs_dir=str(empty_packs))
    client = TestClient(create_app(cfg))
    response = client.get("/api/v1/system/models")
    assert response.status_code == 200
    assert response.json() == []
