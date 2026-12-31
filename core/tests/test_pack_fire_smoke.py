"""Tests for the specialized Fire & Smoke Detection pack (pack_fire_smoke)."""

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings
from products.pack_fire_smoke.alerts import AlertDispatchConfig


def _test_client() -> TestClient:
    """Create a client with an explicitly configured test administrator key."""
    return TestClient(
        create_app(Settings(admin_api_key="test-admin-key")),
        headers={"X-Admin-Key": "test-admin-key"},
    )


def _make_safe_room_png() -> bytes:
    img = np.full((180, 240, 3), (180, 140, 110), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def _make_flame_scene_png() -> bytes:
    img = np.full((220, 300, 3), (25, 25, 30), dtype=np.uint8)
    cv2.circle(img, (150, 120), 42, (20, 145, 255), -1)
    cv2.circle(img, (150, 125), 22, (40, 225, 255), -1)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_fire_smoke_pack_auto_discovered() -> None:
    client = _test_client()
    info = client.get("/api/v1/info").json()
    assert "pack_fire_smoke" in info["loaded_packs"]

    models = client.get("/api/v1/packs/pack_fire_smoke/models").json()
    assert len(models) == 2
    assert models[0]["model_id"] == "fire-smoke-n"


def test_fire_detection_safe_and_critical_images() -> None:
    client = TestClient(create_app())

    safe_resp = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("safe.png", _make_safe_room_png(), "image/png")},
    )
    assert safe_resp.status_code == 200
    safe_data = safe_resp.json()
    assert safe_data["alert_level"] == "safe"
    assert safe_data["alarm_triggered"] is False
    assert safe_data["fire_count"] == 0

    fire_resp = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("fire.png", _make_flame_scene_png(), "image/png")},
    )
    assert fire_resp.status_code == 200
    fire_data = fire_resp.json()
    assert fire_data["alert_level"] == "critical"
    assert fire_data["alarm_triggered"] is True
    assert fire_data["fire_count"] >= 1
    assert "هشدار بحرانی" in fire_data["status_title_fa"]
    assert fire_data["annotated_image_b64"].startswith("data:image/jpeg;base64,")


def test_fire_live_stream_multi_frame_confirmation() -> None:
    client = TestClient(create_app())
    flame_bytes = _make_flame_scene_png()

    f1 = client.post(
        "/api/v1/packs/pack_fire_smoke/detect-stream-frame",
        files={"image": ("f1.png", flame_bytes, "image/png")},
        data={"confirm_frames": "2"},
    ).json()
    assert f1["fire_count"] >= 1
    assert f1["alarm_triggered"] is False
    assert f1["consecutive_alert_frames"] == 1

    f2 = client.post(
        "/api/v1/packs/pack_fire_smoke/detect-stream-frame",
        files={"image": ("f2.png", flame_bytes, "image/png")},
        data={"confirm_frames": "2"},
    ).json()
    assert f2["alarm_triggered"] is True
    assert f2["consecutive_alert_frames"] == 2


def test_alert_config_endpoint_never_returns_credentials() -> None:
    client = TestClient(create_app())
    pack = client.app.state.pack_loader.get_pack("pack_fire_smoke")
    pack._alerts._config = AlertDispatchConfig(
        webhook_url="https://hooks.example.invalid/private-secret",
        telegram_bot_token="123456:TOP-SECRET-TOKEN",
        telegram_chat_id="987654",
        iot_relay_url="http://192.168.1.20/relay?key=private",
        enable_spatial_voice=False,
        min_alert_level="warning",
    )

    response = client.get("/api/v1/packs/pack_fire_smoke/alerts/config")

    assert response.status_code == 200
    body = response.json()
    serialized = response.text
    assert body == {
        "webhook_configured": True,
        "telegram_configured": True,
        "iot_relay_configured": True,
        "enable_spatial_voice": False,
        "min_alert_level": "warning",
    }
    assert "TOP-SECRET-TOKEN" not in serialized
    assert "private-secret" not in serialized
    assert "192.168.1.20" not in serialized



def test_fire_pack_mutations_require_admin_key(tmp_path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        admin_api_key="configured-test-key",
    )
    client = TestClient(create_app(cfg))

    missing = client.post(
        "/api/v1/packs/pack_fire_smoke/reset-monitor",
        data={"camera_id": "cam-main"},
    )
    assert missing.status_code == 401

    wrong = client.post(
        "/api/v1/packs/pack_fire_smoke/reset-monitor",
        headers={"X-Admin-Key": "wrong-key"},
        data={"camera_id": "cam-main"},
    )
    assert wrong.status_code == 401

    allowed = client.post(
        "/api/v1/packs/pack_fire_smoke/reset-monitor",
        headers={"X-Admin-Key": "configured-test-key"},
        data={"camera_id": "cam-main"},
    )
    assert allowed.status_code == 200


def test_fire_pack_mutations_fail_closed_without_admin_key(tmp_path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
        admin_api_key="",
    )
    client = TestClient(create_app(cfg))
    response = client.post(
        "/api/v1/packs/pack_fire_smoke/reset-monitor",
        data={"camera_id": "cam-main"},
    )
    assert response.status_code == 503
