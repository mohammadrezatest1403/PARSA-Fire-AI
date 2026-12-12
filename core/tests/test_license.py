"""Tests for offline license signing, verification, and Pro activation."""

from pathlib import Path

from fastapi.testclient import TestClient

from parsa_core.edition_manager.license import generate_license_key, verify_license_key
from parsa_core.app import create_app
from parsa_core.config import Settings


def test_license_key_sign_and_verify() -> None:
    secret = "test-fire-secret"
    key = generate_license_key(secret=secret, packs=["pack_fire_smoke"], customer="factory-1")
    payload = verify_license_key(license_key=key, secret=secret)
    edition_val = payload["edition"] if isinstance(payload, dict) else payload.edition
    packs_val = payload["packs"] if isinstance(payload, dict) else payload.packs
    assert edition_val == "pro"
    assert packs_val == ["pack_fire_smoke"]


def test_customer_license_activation_unlocks_fire_pro(tmp_path: Path) -> None:
    secret = "test-fire-secret"
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "fire.db"),
        license_secret=secret,
    )
    client = TestClient(create_app(cfg))

    key = generate_license_key(secret=secret, packs=["pack_fire_smoke"])
    act = client.post("/api/v1/editions/activate", json={"license_key": key})
    assert act.status_code == 200
    editions = act.json()
    assert editions[0]["pack_id"] == "pack_fire_smoke"
    assert editions[0]["edition"] == "pro"
