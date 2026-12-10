"""Tests for the reference pack_vision_qa discovered dynamically by Core."""

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app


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
    assert data["inference_mode"] == "fallback_no_model"


def test_vision_qa_pro_endpoint_blocked_on_free() -> None:
    client = TestClient(create_app())
    response = client.post("/api/v1/packs/pack_vision_qa/analyze-pro")
    assert response.status_code == 403
