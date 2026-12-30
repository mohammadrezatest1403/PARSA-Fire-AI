"""Spatial bilingual voice alerts, Webhook/Telegram notifications, and IoT relay dispatcher."""

import json
import os
import tempfile
import threading
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class AlertDispatchConfig(BaseModel):
    """Configuration for external fire alarm relays, webhooks, and spatial voice."""

    webhook_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    iot_relay_url: str = ""
    enable_spatial_voice: bool = True
    min_alert_level: Literal["warning", "critical"] = "critical"


class AlertDispatchLog(BaseModel):
    """Audit entry for an outbound alert or hardware relay command."""

    timestamp_iso: str
    channel: str
    status: str
    detail_fa: str


def build_spatial_announcement(
    camera_name_fa: str,
    location_fa: str,
    alert_level: str,
) -> str:
    """Create a bilingual Persian + English spatial voice announcement for TTS."""
    if alert_level == "critical":
        return (
            f"هشدار بحرانی! آتش‌سوزی در {camera_name_fa} واقع در {location_fa} شناسایی شد. "
            f"Critical fire alert detected in {location_fa}."
        )
    if alert_level == "warning":
        return (
            f"توجه! دود در {camera_name_fa} واقع در {location_fa} مشاهده شد. "
            f"Warning: smoke detected in {location_fa}."
        )
    return ""


class SmartAlertDispatcher:
    """Dispatches spatial voice scripts, webhooks, Telegram alerts, and IoT relay triggers."""

    def __init__(self, config_path: str | Path) -> None:
        self.config_path = Path(config_path)
        self._config = AlertDispatchConfig()
        self._logs: deque[AlertDispatchLog] = deque(maxlen=40)
        self._load()

    def _load(self) -> None:
        """Load alert settings without silently replacing an invalid file with defaults."""
        if not self.config_path.is_file():
            return
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            self._config = AlertDispatchConfig.model_validate(raw)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError(
                f"Alert configuration '{self.config_path}' is invalid; "
                "the original file was preserved. Repair or restore it before startup."
            ) from exc

    def get_config(self) -> AlertDispatchConfig:
        return self._config.model_copy(deep=True)

    def update_config(self, cfg: AlertDispatchConfig) -> AlertDispatchConfig:
        """Persist new settings atomically, then publish them to active dispatchers."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(cfg.model_dump(), ensure_ascii=False, indent=2)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.config_path.parent,
                prefix=f".{self.config_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(serialized)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, self.config_path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        self._config = cfg.model_copy(deep=True)
        return self.get_config()

    def list_logs(self) -> list[AlertDispatchLog]:
        return list(self._logs)

    def _append_log(self, channel: str, status: str, detail_fa: str) -> AlertDispatchLog:
        entry = AlertDispatchLog(
            timestamp_iso=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            channel=channel,
            status=status,
            detail_fa=detail_fa,
        )
        self._logs.appendleft(entry)
        return entry

    def _post_json(self, url: str, payload: dict[str, object], channel: str, label: str) -> None:
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                code = getattr(resp, "status", 200)
            self._append_log(channel, "sent", f"{label} با موفقیت ارسال شد (HTTP {code})")
        except Exception as exc:
            # Network exceptions may include full request URLs (including Telegram bot tokens
            # or secret query parameters). Keep diagnostics useful without leaking credentials.
            self._append_log(
                channel,
                "error",
                f"خطا در ارسال {label} ({type(exc).__name__})",
            )

    def dispatch_if_needed(
        self,
        *,
        alert_level: str,
        camera_name_fa: str,
        location_fa: str,
        status_title_fa: str,
        incident_id: str | None = None,
    ) -> str:
        """Return spatial voice text and trigger configured webhooks/IoT relays asynchronously."""
        if alert_level not in {"warning", "critical"}:
            return ""

        voice_text = (
            build_spatial_announcement(camera_name_fa, location_fa, alert_level)
            if self._config.enable_spatial_voice
            else ""
        )

        should_fire = (
            self._config.min_alert_level == "warning" or alert_level == "critical"
        )
        if not should_fire:
            return voice_text

        payload: dict[str, object] = {
            "source": "PARSA_Fire_AI",
            "alert_level": alert_level,
            "camera_name_fa": camera_name_fa,
            "location_fa": location_fa,
            "status_title_fa": status_title_fa,
            "incident_id": incident_id,
        }

        if self._config.webhook_url.strip():
            threading.Thread(
                target=self._post_json,
                args=(self._config.webhook_url.strip(), payload, "webhook", "وب‌هوک هشدار"),
                daemon=True,
            ).start()

        if self._config.iot_relay_url.strip():
            threading.Thread(
                target=self._post_json,
                args=(
                    self._config.iot_relay_url.strip(),
                    {"relay": "ON", "reason": alert_level, "zone": location_fa},
                    "iot_relay",
                    "فرمان رله سخت‌افزاری / آژیر سوله",
                ),
                daemon=True,
            ).start()

        if self._config.telegram_bot_token.strip() and self._config.telegram_chat_id.strip():
            tg_url = (
                f"https://api.telegram.org/bot{self._config.telegram_bot_token.strip()}/sendMessage"
            )
            tg_payload: dict[str, object] = {
                "chat_id": self._config.telegram_chat_id.strip(),
                "text": f"🚨 {status_title_fa}\n📍 محل: {camera_name_fa} ({location_fa})",
            }
            threading.Thread(
                target=self._post_json,
                args=(tg_url, tg_payload, "telegram", "پیام تلگرام"),
                daemon=True,
            ).start()

        return voice_text

    def send_test_signal(self) -> AlertDispatchLog:
        """Record and trigger a safe test pulse for configured alert channels."""
        self.dispatch_if_needed(
            alert_level="critical",
            camera_name_fa="تست آزمایشگاهی",
            location_fa="اتاق فرماندهی PARSA Fire AI",
            status_title_fa="تست عملکرد آژیر، وب‌هوک و رله سخت‌افزاری",
            incident_id="TEST-SIGNAL",
        )
        return self._append_log(
            "system_test",
            "ok",
            "پالس تست هشدار صوتی و خروجی‌های متصل اجرا شد.",
        )
