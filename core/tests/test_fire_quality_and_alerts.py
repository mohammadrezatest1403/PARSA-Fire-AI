"""Automated quality, simulator scenarios, and spatial alert dispatch tests."""

from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings


def test_lab_scenarios_and_false_alarm_rejection(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
    )
    client = TestClient(create_app(cfg))

    # 1. Night fire activates low-light CLAHE, critical alarm & spatial voice
    night = client.post("/api/v1/packs/pack_fire_smoke/simulate/night_fire").json()
    assert night["alert_level"] == "critical"
    assert night["low_light_enhanced"] is True
    assert night["alarm_triggered"] is True
    assert "Critical fire alert" in night["spatial_announcement_fa"]

    # 2. Early smoldering smoke triggers warning before flames appear
    smoke = client.post("/api/v1/packs/pack_fire_smoke/simulate/early_smoke").json()
    assert smoke["alert_level"] == "warning"
    assert smoke["smoke_count"] >= 1

    # 3. Static orange lamp trap over 3 stream frames is rejected by flicker physics
    client.post("/api/v1/packs/pack_fire_smoke/reset-monitor")
    trap_res: dict[str, object] = {}
    for _ in range(3):
        trap_res = client.post(
            "/api/v1/packs/pack_fire_smoke/simulate/false_alarm_lamp",
            data={"is_stream": "true"},
        ).json()
    assert trap_res["alert_level"] == "safe"
    assert int(str(trap_res["false_alarm_filtered_count"])) >= 1


def test_spatial_alerts_config_and_test_pulse(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "parsa.db"),
    )
    client = TestClient(create_app(cfg))

    upd = client.put(
        "/api/v1/packs/pack_fire_smoke/alerts/config",
        json={
            "webhook_url": "",
            "telegram_bot_token": "",
            "telegram_chat_id": "",
            "iot_relay_url": "",
            "enable_spatial_voice": True,
            "min_alert_level": "warning",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["min_alert_level"] == "warning"

    pulse = client.post("/api/v1/packs/pack_fire_smoke/alerts/test")
    assert pulse.status_code == 200
    assert pulse.json()["status"] == "ok"

    logs = client.get("/api/v1/packs/pack_fire_smoke/alerts/logs").json()
    assert len(logs) >= 1
