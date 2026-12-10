"""Tests for the reference pack_vision_qa and YOLOv8 ONNX decoder."""

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app

from products.pack_vision_qa.yolo_onnx import decode_yolov8_output


def _make_sample_png() -> bytes:
    img = np.full((120, 160, 3), 180, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def test_vision_qa_pack_is_auto_discovered() -> None:
    client = TestClient(create_app())
    info = client.get("/api/v1/info").json()
    assert "pack_vision_qa" in info["loaded_packs"]

    packs = client.get("/api/v1/packs").json()
    assert any(p["pack_id"] == "pack_vision_qa" for p in packs)


def test_vision_qa_analyze_endpoint() -> None:
    client = TestClient(create_app())
    png_bytes = _make_sample_png()

    response = client.post(
        "/api/v1/packs/pack_vision_qa/analyze",
        files={"image": ("sample.png", png_bytes, "image/png")},
        data={"question": "نور این تصویر چطور است؟"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["pack_id"] == "pack_vision_qa"
    assert data["image_width"] == 160
    assert data["image_height"] == 120
    assert "روشن" in data["answer_fa"]
    assert data["inference_mode"] in {"fallback_no_model", "onnx_yolov8"}


def test_vision_qa_pro_endpoint_blocked_on_free() -> None:
    client = TestClient(create_app())
    response = client.post("/api/v1/packs/pack_vision_qa/analyze-pro")
    assert response.status_code == 403


def test_decode_yolov8_output_synthetic_tensor() -> None:
    # Synthetic YOLOv8 output: shape (1, 84, 2) -> 2 candidate boxes
    raw = np.zeros((1, 84, 2), dtype=np.float32)
    # Box 0: class 0 ('person' -> 'شخص') with confidence 0.88
    raw[0, 0:4, 0] = [100.0, 120.0, 50.0, 80.0]
    raw[0, 4 + 0, 0] = 0.88
    # Box 1: class 63 ('laptop' -> 'لپ‌تاپ') with confidence 0.76
    raw[0, 0:4, 1] = [300.0, 250.0, 90.0, 60.0]
    raw[0, 4 + 63, 1] = 0.76

    detections = decode_yolov8_output(raw, conf_threshold=0.5)
    assert len(detections) == 2
    labels_fa = {d.label_fa for d in detections}
    assert labels_fa == {"شخص", "لپ‌تاپ"}
