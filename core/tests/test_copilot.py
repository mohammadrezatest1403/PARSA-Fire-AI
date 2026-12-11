"""Tests for PARSA Vision Copilot domain assistant and visual aesthetics telemetry."""

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app


def _make_warm_bright_png() -> bytes:
    img = np.full((140, 220, 3), (120, 175, 220), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_vision_qa_returns_aesthetics_telemetry() -> None:
    client = TestClient(create_app())
    resp = client.post(
        "/api/v1/packs/pack_vision_qa/analyze",
        files={"image": ("warm.png", _make_warm_bright_png(), "image/png")},
        data={"question": "وضعیت این تصویر چطور است؟"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["lighting_status"] == "روشن"
    assert "گرم" in data["color_tone_fa"]
    assert isinstance(data["sharpness_status"], str)


def test_vision_copilot_mood_and_features_chat() -> None:
    client = TestClient(create_app())

    status_resp = client.get("/api/v1/copilot/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["available"] is True

    scene = {
        "image_width": 800,
        "image_height": 600,
        "lighting_status": "روشن",
        "color_tone_fa": "متعادل و طبیعی",
        "sharpness_status": "واضح و شارپ",
        "inference_mode": "onnx_multi_yolo",
        "selected_model_id": "yolov8n-detector",
        "detected_objects": [
            {
                "label_en": "person",
                "label_fa": "شخص",
                "confidence": 0.92,
                "bbox_xywh": [50, 90, 200, 420],
            },
            {
                "label_en": "laptop",
                "label_fa": "لپ‌تاپ",
                "confidence": 0.87,
                "bbox_xywh": [320, 280, 180, 140],
            },
        ],
    }

    mood_resp = client.post(
        "/api/v1/copilot/chat",
        json={"message": "حالت و فضای این عکس چطوره؟", "history": [], "visual_context": scene},
    )
    assert mood_resp.status_code == 200
    mood_data = mood_resp.json()
    assert mood_data["in_domain"] is True
    assert "روشن" in mood_data["reply_fa"]
    assert "فضای کاری" in mood_data["reply_fa"]

    features_resp = client.post(
        "/api/v1/copilot/chat",
        json={"message": "امکانات و جزئیات عکس رو بگو", "history": [], "visual_context": scene},
    )
    assert features_resp.status_code == 200
    feat_data = features_resp.json()
    assert "شخص" in feat_data["reply_fa"]
    assert "لپ‌تاپ" in feat_data["reply_fa"]

    off_resp = client.post(
        "/api/v1/copilot/chat",
        json={"message": "تحلیل قیمت بیت کوین چطور است؟", "history": []},
    )
    assert off_resp.status_code == 200
    assert off_resp.json()["in_domain"] is False
