"""Regression tests for alert configuration persistence."""

import json
from pathlib import Path

import pytest

from products.pack_fire_smoke.alerts import AlertDispatchConfig, SmartAlertDispatcher


def test_invalid_alert_config_is_preserved_and_reported(tmp_path: Path) -> None:
    config_path = tmp_path / "alerts.json"
    original = '{"min_alert_level": "not-a-valid-level"}'
    config_path.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="original file was preserved"):
        SmartAlertDispatcher(config_path)

    assert config_path.read_text(encoding="utf-8") == original


def test_alert_config_is_saved_and_reloaded(tmp_path: Path) -> None:
    config_path = tmp_path / "nested" / "alerts.json"
    dispatcher = SmartAlertDispatcher(config_path)
    expected = AlertDispatchConfig(
        webhook_url="https://example.invalid/hook",
        enable_spatial_voice=False,
        min_alert_level="warning",
    )

    saved = dispatcher.update_config(expected)
    assert saved == expected
    assert json.loads(config_path.read_text(encoding="utf-8"))["min_alert_level"] == "warning"

    reloaded = SmartAlertDispatcher(config_path)
    assert reloaded.get_config() == expected


def test_get_config_returns_an_independent_copy(tmp_path: Path) -> None:
    dispatcher = SmartAlertDispatcher(tmp_path / "alerts.json")
    exposed = dispatcher.get_config()
    exposed.webhook_url = "https://attacker.invalid/"

    assert dispatcher.get_config().webhook_url == ""
