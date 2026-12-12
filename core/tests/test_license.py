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
    payload = verify_license_key(license_key=key, secret=secret)
    edition_val = getattr(payload.edition, "value", payload.edition)
    assert payload.pack_id == "pack_fire_smoke"
    assert str(edition_val).lower() == "pro"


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
