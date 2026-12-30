"""Multi-camera registry, RTSP/HTTP frame grabber, and ROI zone filtering."""

import json
import os
import tempfile
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from pydantic import BaseModel, Field

from products.pack_fire_smoke.detector import FireDetectionResult

DEFAULT_CAMERA_ID = "cam-main"


class RoiZone(BaseModel):
    """Normalized rectangular Region of Interest (0.0 to 1.0) on a camera view."""

    zone_id: str
    name_fa: str
    zone_type: Literal["ignore", "critical"] = "critical"
    x_pct: float = Field(ge=0.0, le=1.0)
    y_pct: float = Field(ge=0.0, le=1.0)
    w_pct: float = Field(gt=0.0, le=1.0)
    h_pct: float = Field(gt=0.0, le=1.0)


class CameraChannel(BaseModel):
    """Registered camera feed in the PARSA Fire AI control room."""

    camera_id: str
    name_fa: str
    location_fa: str = "محوطه اصلی"
    source_type: Literal["browser_cam", "rtsp", "http_snapshot"] = "browser_cam"
    stream_url: str = ""
    enabled: bool = True
    zones: list[RoiZone] = Field(default_factory=list)


def grab_camera_frame_bgr(stream_url: str) -> np.ndarray:
    """Capture a single BGR frame from an RTSP, HTTP, video file, or local device source."""
    target = stream_url.strip()
    if not target:
        raise ValueError("آدرس جریان ویدیویی دوربین خالی است.")

    source: int | str = int(target) if target.isdigit() else target
    cap = cv2.VideoCapture(source)
    try:
        if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC"):
            cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000)
        if not cap.isOpened():
            raise ValueError(f"اتصال به دوربین '{target}' برقرار نشد.")
        ok, frame = cap.read()
        if not ok or frame is None or frame.size == 0:
            raise ValueError(f"فریمی از دوربین '{target}' دریافت نشد.")
        return np.asarray(frame, dtype=np.uint8)
    finally:
        cap.release()


def draw_zones_on_bgr(image_bgr: np.ndarray, zones: list[RoiZone]) -> np.ndarray:
    """Overlay configured ignore (green) and critical (magenta) ROI zones on BGR frame."""
    if not zones:
        return image_bgr
    canvas = image_bgr.copy()
    h, w = canvas.shape[:2]
    for z in zones:
        x1 = max(0, int(z.x_pct * w))
        y1 = max(0, int(z.y_pct * h))
        x2 = min(w - 1, int((z.x_pct + z.w_pct) * w))
        y2 = min(h - 1, int((z.y_pct + z.h_pct) * h))
        color = (129, 185, 16) if z.zone_type == "ignore" else (216, 70, 239)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        tag = f"ZONE: {z.zone_type.upper()}"
        cv2.putText(
            canvas,
            tag,
            (x1 + 4, max(16, y1 + 16)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            color,
            1,
            cv2.LINE_AA,
        )
    return canvas


class ZoneAndCameraManager:
    """Persists multi-camera channels and applies ROI ignore/critical zone rules."""

    def __init__(self, storage_path: str | Path) -> None:
        self.storage_path = Path(storage_path)
        self._cameras: dict[str, CameraChannel] = {}
        self._load()
        if DEFAULT_CAMERA_ID not in self._cameras:
            self._cameras[DEFAULT_CAMERA_ID] = CameraChannel(
                camera_id=DEFAULT_CAMERA_ID,
                name_fa="دوربین اصلی",
                location_fa="محوطه مرکزی",
                source_type="browser_cam",
            )
            self._save()

    def _load(self) -> None:
        """Load camera configuration without silently discarding malformed data."""
        if not self.storage_path.is_file():
            return

        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise ValueError("the top-level JSON value must be a list")
            loaded: dict[str, CameraChannel] = {}
            for item in raw:
                cam = CameraChannel.model_validate(item)
                loaded[cam.camera_id] = cam
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError(
                f"Camera configuration '{self.storage_path}' is invalid; "
                "the original file was preserved. Repair or restore it before startup."
            ) from exc

        self._cameras = loaded

    def _save(self, cameras: dict[str, CameraChannel] | None = None) -> None:
        """Atomically persist a camera registry snapshot without partial JSON writes."""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        registry = self._cameras if cameras is None else cameras
        payload = [cam.model_dump() for cam in registry.values()]
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.storage_path.parent,
                prefix=f".{self.storage_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(serialized)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, self.storage_path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def list_cameras(self) -> list[CameraChannel]:
        return [cam.model_copy(deep=True) for cam in self._cameras.values()]

    def get_camera(self, camera_id: str) -> CameraChannel:
        cam = self._cameras.get(camera_id)
        if cam is None:
            return CameraChannel(
                camera_id=camera_id,
                name_fa=camera_id,
                location_fa="محوطه پایش",
                source_type="browser_cam",
            )
        return cam.model_copy(deep=True)

    def upsert_camera(self, cam: CameraChannel) -> CameraChannel:
        candidate = {key: value.model_copy(deep=True) for key, value in self._cameras.items()}
        updated = cam.model_copy(deep=True)
        existing = candidate.get(updated.camera_id)
        if existing and not updated.zones:
            updated.zones = existing.zones
        candidate[updated.camera_id] = updated
        self._save(candidate)
        self._cameras = candidate
        return updated.model_copy(deep=True)

    def delete_camera(self, camera_id: str) -> bool:
        if camera_id == DEFAULT_CAMERA_ID or camera_id not in self._cameras:
            return False
        candidate = {key: value.model_copy(deep=True) for key, value in self._cameras.items()}
        del candidate[camera_id]
        self._save(candidate)
        self._cameras = candidate
        return True

    def set_camera_zones(self, camera_id: str, zones: list[RoiZone]) -> CameraChannel:
        candidate = {key: value.model_copy(deep=True) for key, value in self._cameras.items()}
        cam = candidate.get(camera_id) or CameraChannel(
            camera_id=camera_id,
            name_fa=camera_id,
            location_fa="محوطه پایش",
            source_type="browser_cam",
        )
        cam.zones = [zone.model_copy(deep=True) for zone in zones]
        candidate[camera_id] = cam
        self._save(candidate)
        self._cameras = candidate
        return cam.model_copy(deep=True)

    def filter_detections_by_zones(
        self,
        camera_id: str,
        detections: list[FireDetectionResult],
        img_w: int,
        img_h: int,
    ) -> tuple[list[FireDetectionResult], int, list[str]]:
        """Drop hits inside ignore zones and boost hits inside critical zones."""
        cam = self.get_camera(camera_id)
        if not cam.zones or img_w <= 0 or img_h <= 0:
            return detections, 0, []

        kept: list[FireDetectionResult] = []
        ignored_hits = 0
        critical_triggered: list[str] = []

        for det in detections:
            if len(det.bbox_xywh) != 4:
                kept.append(det)
                continue
            x, y, bw, bh = det.bbox_xywh
            cx = (x + bw / 2.0) / float(img_w)
            cy = (y + bh / 2.0) / float(img_h)

            is_ignored = False
            matched_critical: str | None = None

            for z in cam.zones:
                in_x = z.x_pct <= cx <= (z.x_pct + z.w_pct)
                in_y = z.y_pct <= cy <= (z.y_pct + z.h_pct)
                if in_x and in_y:
                    if z.zone_type == "ignore":
                        is_ignored = True
                        break
                    matched_critical = z.name_fa

            if is_ignored:
                ignored_hits += 1
                continue

            if matched_critical is not None:
                if matched_critical not in critical_triggered:
                    critical_triggered.append(matched_critical)
                boosted = round(min(0.99, det.confidence + 0.08), 3)
                kept.append(
                    FireDetectionResult(
                        class_id=det.class_id,
                        label_en=det.label_en,
                        label_fa=det.label_fa,
                        confidence=boosted,
                        bbox_xywh=det.bbox_xywh,
                    )
                )
            else:
                kept.append(det)

        return kept, ignored_hits, critical_triggered
