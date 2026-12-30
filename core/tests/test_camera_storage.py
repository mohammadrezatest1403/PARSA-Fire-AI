"""Regression tests for safe persistence of camera configuration."""

import json
from pathlib import Path

import pytest

from products.pack_fire_smoke.zones import CameraChannel, ZoneAndCameraManager


def test_invalid_camera_config_is_preserved_and_reported(tmp_path: Path) -> None:
    config_path = tmp_path / "cameras.json"
    original = '{"not": "a camera list"}'
    config_path.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="original file was preserved"):
        ZoneAndCameraManager(config_path)

    assert config_path.read_text(encoding="utf-8") == original


def test_camera_config_is_persisted_and_reloaded(tmp_path: Path) -> None:
    config_path = tmp_path / "nested" / "cameras.json"
    manager = ZoneAndCameraManager(config_path)
    manager.upsert_camera(
        CameraChannel(
            camera_id="cam-test",
            name_fa="دوربین آزمایشی",
            location_fa="سالن تست",
        )
    )

    stored = json.loads(config_path.read_text(encoding="utf-8"))
    assert any(item["camera_id"] == "cam-test" for item in stored)

    reloaded = ZoneAndCameraManager(config_path)
    assert reloaded.get_camera("cam-test").name_fa == "دوربین آزمایشی"
