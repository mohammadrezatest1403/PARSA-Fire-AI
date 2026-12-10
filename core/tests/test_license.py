"""Tests for offline HMAC license generation, verification, and Pro report unlocking."""

from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings
from parsa_core.edition_manager import generate_license_key, verify_license_key


def _make_sample_png() -> bytes:
    img = np.full((100, 140, 3), 160, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_license_key_sign_and_verify() -> None:
    secret = "test-master-secret"
    key = generate_license_key("pack_vision_qa", secret=secret, nonce="ABC123")
    assert key.startswith("PARSA-VQA-PRO-ABC123-")
    assert verify_license_key(key, secret=secret) == "pack_vision_qa"


def test_customer_license_activation_unlocks_pro_report(tmp_path: Path) -> None:
    secret = "seller-secret-key"
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        license_secret=secret,
    )
    client = TestClient(create_app(cfg))

    # 1. Before activation, Pro report is blocked
    assert client.post("/api/v1/packs/pack_vision_qa/analyze-pro").status_code == 403

    # 2. Tampered key is rejected
    bad_resp = client.post(
        "/api/v1/editions/activate",
        json={"license_key": "PARSA-VQA-PRO-ABC123-000000000000"},
    )
    assert bad_resp.status_code == 400

    # 3. Valid seller-generated key unlocks Pro
    valid_key = generate_license_key("pack_vision_qa", secret=secret)
    ok_resp = client.post("/api/v1/editions/activate", json={"license_key": valid_key})
    assert ok_resp.status_code == 200
    assert ok_resp.json()[0]["edition"] == "pro"

    # 4. Pro analytical report endpoint now works with an image
    report_resp = client.post(
        "/api/v1/packs/pack_vision_qa/analyze-pro",
        files={"image": ("test.png", _make_sample_png(), "image/png")},
        data={"question": "گزارش کامل بده"},
    )
    assert report_resp.status_code == 200
    data = report_resp.json()
    assert data["edition"] == "pro"
    assert "گزارش تحلیلی PARSA AI Pro" in data["report_text_fa"]
