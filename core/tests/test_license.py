"""Tests for offline license signing, verification, and Pro activation."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings
from parsa_core.edition_manager import generate_license_key, verify_license_key


def test_license_key_sign_and_verify() -> None:
    secret = "test-fire-secret"
    key = generate_license_key(pack_id="pack_fire_smoke", secret=secret)
    assert key.startswith("PARSA-FIRE-PRO-")
    verified_pack_id = verify_license_key(license_key=key, secret=secret)
    assert verified_pack_id == "pack_fire_smoke"


def test_customer_license_activation_unlocks_fire_pro(tmp_path: Path) -> None:
    secret = "test-fire-secret"
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "fire.db"),
        license_secret=secret,
    )
    client = TestClient(create_app(cfg))

    key = generate_license_key(pack_id="pack_fire_smoke", secret=secret)
    act = client.post("/api/v1/editions/activate", json={"license_key": key})
    assert act.status_code == 200
    editions = act.json()
    assert editions[0]["pack_id"] == "pack_fire_smoke"
    assert editions[0]["edition"] == "pro"


def test_retired_vision_qa_pack_is_not_licensable() -> None:
    import pytest

    with pytest.raises(ValueError, match="Unsupported pack_id"):
        generate_license_key(pack_id="pack_vision_qa", secret="test-fire-secret")


def test_license_activation_fails_closed_without_signing_secret(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        license_secret="",
    )
    client = TestClient(create_app(cfg))
    response = client.post(
        "/api/v1/editions/activate",
        json={"license_key": "PARSA-FIRE-PRO-ABC123-INVALID"},
    )
    assert response.status_code == 503


def test_license_generation_rejects_empty_signing_secret() -> None:
    import pytest

    with pytest.raises(ValueError, match="must not be empty"):
        generate_license_key(pack_id="pack_fire_smoke", secret="")
