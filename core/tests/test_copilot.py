"""Tests for specialized PARSA Fire Safety Copilot."""

from fastapi.testclient import TestClient
from parsa_core.app import create_app


def test_fire_safety_copilot_guidance_and_domain_guard() -> None:
    client = TestClient(create_app())

    status_resp = client.get("/api/v1/copilot/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["available"] is True

    scene = {
        "image_width": 640,
        "image_height": 480,
        "alert_level": "critical",
        "fire_count": 1,
        "smoke_count": 1,
        "lighting_status": "تاریک",
        "inference_mode": "builtin_fire_sensor",
        "selected_model_id": "builtin-fire-sensor",
        "detected_objects": [
            {
                "label_en": "fire",
                "label_fa": "آتش / شعله",
                "confidence": 0.91,
                "bbox_xywh": [210, 180, 140, 160],
                "zone_fa": "مرکز تصویر",
            }
        ],
    }

    chat_resp = client.post(
        "/api/v1/copilot/chat",
        json={"message": "نوع خاموش‌کننده مناسب چیست؟", "history": [], "visual_context": scene},
    )
    assert chat_resp.status_code == 200
    data = chat_resp.json()
    assert data["in_domain"] is True
    assert "CO2" in data["reply_fa"]

    off_resp = client.post(
        "/api/v1/copilot/chat",
        json={"message": "تحلیل قیمت بیت کوین چطور است؟", "history": []},
    )
    assert off_resp.status_code == 200
    assert off_resp.json()["in_domain"] is False
