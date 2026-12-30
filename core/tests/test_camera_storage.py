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



def test_failed_camera_save_does_not_publish_unpersisted_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from products.pack_fire_smoke import zones

    config_path = tmp_path / "cameras.json"
    manager = ZoneAndCameraManager(config_path)
    original = CameraChannel(
        camera_id="cam-test",
        name_fa="دوربین قبلی",
        location_fa="سالن تست",
    )
    manager.upsert_camera(original)
    persisted_before = config_path.read_text(encoding="utf-8")

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("simulated disk failure")

    monkeypatch.setattr(zones.os, "replace", fail_replace)
    changed = original.model_copy(update={"name_fa": "دوربین جدید"})
    with pytest.raises(OSError, match="simulated disk failure"):
        manager.upsert_camera(changed)

    assert manager.get_camera("cam-test").name_fa == "دوربین قبلی"
    assert config_path.read_text(encoding="utf-8") == persisted_before


def test_camera_accessors_return_independent_models(tmp_path: Path) -> None:
    manager = ZoneAndCameraManager(tmp_path / "cameras.json")
    camera = CameraChannel(
        camera_id="cam-copy",
        name_fa="دوربین اصلی",
        location_fa="سالن تست",
    )
    manager.upsert_camera(camera)

    exposed = manager.get_camera("cam-copy")
    exposed.name_fa = "تغییر ناخواسته"
    listed = manager.list_cameras()
    listed_camera = next(item for item in listed if item.camera_id == "cam-copy")
    listed_camera.name_fa = "تغییر در فهرست"

    assert manager.get_camera("cam-copy").name_fa == "دوربین اصلی"
