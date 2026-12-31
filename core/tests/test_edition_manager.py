"""Tests for SQLite EditionManager persistence and Fire/Smoke Pro tier gating."""

from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings
from parsa_core.edition_manager import EditionManager
from parsa_core.pack_api import Edition


def _dummy_png() -> bytes:
    img = np.zeros((64, 64, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_edition_manager_sqlite_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "editions.db"
    mgr = EditionManager(db_path=str(db_file))
    assert mgr.get_edition("pack_fire_smoke") == Edition.FREE

    mgr.set_edition("pack_fire_smoke", Edition.PRO)
    mgr_reloaded = EditionManager(db_path=str(db_file))
    assert mgr_reloaded.get_edition("pack_fire_smoke") == Edition.PRO


def test_edition_gating_requires_admin_key_and_unlocks_pro(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        admin_api_key="secret-test-key",
    )
    client = TestClient(create_app(cfg))
    admin_headers = {"X-Admin-Key": "secret-test-key"}

    # 1. Initially FREE -> Pro fire model blocked with 403
    blocked = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("test.png", _dummy_png(), "image/png")},
        data={"model_id": "fire-smoke-s"},
    )
    assert blocked.status_code == 403

    # 2. Updating edition without admin key returns 401
    unauth = client.put(
        "/api/v1/editions/pack_fire_smoke",
        json={"edition": "pro"},
    )
    assert unauth.status_code == 401

    # 3. Updating edition with admin key unlocks PRO
    unlock = client.put(
        "/api/v1/editions/pack_fire_smoke",
        headers=admin_headers,
        json={"edition": "pro"},
    )
    assert unlock.status_code == 200
    assert unlock.json()["edition"] == "pro"

    # 4. Pro tier gate now passes (404 only because fire_smoke_s.onnx is not on disk)
    unlocked_resp = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("test.png", _dummy_png(), "image/png")},
        data={"model_id": "fire-smoke-s"},
    )
    assert unlocked_resp.status_code in {200, 404}


def test_admin_endpoint_fails_closed_when_admin_key_is_unconfigured(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        admin_api_key="",
    )
    client = TestClient(create_app(cfg))
    response = client.put(
        "/api/v1/editions/pack_fire_smoke",
        json={"edition": "pro"},
    )
    assert response.status_code == 503
