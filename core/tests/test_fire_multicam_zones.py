"""Tests for Multi-Cam channels, RTSP/video polling, and ROI ignore/critical zones."""

from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings


def _make_flame_image_bytes() -> bytes:
    img = np.full((240, 320, 3), (20, 20, 25), dtype=np.uint8)
    # Flame located at center (160, 120) -> normalized (0.5, 0.5)
    cv2.circle(img, (160, 120), 38, (20, 145, 255), -1)
    cv2.circle(img, (160, 125), 20, (40, 225, 255), -1)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    return encoded.tobytes()


def _make_flame_video_file(video_path: Path) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
    writer = cv2.VideoWriter(str(video_path), fourcc, 5.0, (320, 240))
    for radius in (26, 36, 44):
        frame = np.full((240, 320, 3), (20, 20, 25), dtype=np.uint8)
        cv2.circle(frame, (160, 120), radius, (20, 150, 255), -1)
        writer.write(frame)
    writer.release()


def test_roi_ignore_and_critical_zones(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "fire.db"),
    )
    client = TestClient(create_app(cfg))
    flame_bytes = _make_flame_image_bytes()

    # 1. Configure an IGNORE zone covering the center (stove/welding area)
    zones_resp = client.put(
        "/api/v1/packs/pack_fire_smoke/cameras/cam-main/zones",
        json=[
            {
                "zone_id": "z-stove",
                "name_fa": "اجاق گاز صنعتی",
                "zone_type": "ignore",
                "x_pct": 0.30,
                "y_pct": 0.30,
                "w_pct": 0.40,
                "h_pct": 0.40,
            }
        ],
    )
    assert zones_resp.status_code == 200

    # Flame inside ignore zone must not trigger an alarm
    res_ignored = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("stove.png", flame_bytes, "image/png")},
        data={"camera_id": "cam-main"},
    ).json()
    assert res_ignored["alert_level"] == "safe"
    assert res_ignored["ignored_zone_hits"] >= 1

    # 2. Switch zone to CRITICAL (electrical panel) -> triggers priority alert
    client.put(
        "/api/v1/packs/pack_fire_smoke/cameras/cam-main/zones",
        json=[
            {
                "zone_id": "z-panel",
                "name_fa": "تابلو برق اصلی",
                "zone_type": "critical",
                "x_pct": 0.30,
                "y_pct": 0.30,
                "w_pct": 0.40,
                "h_pct": 0.40,
            }
        ],
    )
    res_crit = client.post(
        "/api/v1/packs/pack_fire_smoke/detect",
        files={"image": ("panel.png", flame_bytes, "image/png")},
        data={"camera_id": "cam-main"},
    ).json()
    assert res_crit["alert_level"] == "critical"
    assert "تابلو برق اصلی" in res_crit["critical_zones_triggered"]


def test_multicam_registration_and_stream_polling(tmp_path: Path) -> None:
    cfg = Settings(
        models_dir=str(tmp_path / "models"),
        db_path=str(tmp_path / "fire.db"),
    )
    client = TestClient(create_app(cfg))

    video_file = tmp_path / "warehouse_cam.avi"
    _make_flame_video_file(video_file)

    reg = client.post(
        "/api/v1/packs/pack_fire_smoke/cameras",
        json={
            "camera_id": "cam-warehouse-1",
            "name_fa": "دوربین انبار ۱",
            "location_fa": "سالن مواد اولیه",
            "source_type": "rtsp",
            "stream_url": str(video_file),
        },
    )
    assert reg.status_code == 200

    cams = client.get("/api/v1/packs/pack_fire_smoke/cameras").json()
    assert any(c["camera_id"] == "cam-warehouse-1" for c in cams)

    poll = client.post(
        "/api/v1/packs/pack_fire_smoke/cameras/cam-warehouse-1/poll",
        data={"confirm_frames": "1"},
    )
    assert poll.status_code == 200
    pdata = poll.json()
    assert pdata["camera_id"] == "cam-warehouse-1"
    assert pdata["alert_level"] == "critical"
    assert "دوربین انبار ۱" in pdata["status_title_fa"]
