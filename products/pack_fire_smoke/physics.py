"""Spatio-temporal fire physics, low-light enhancement, and false-alarm filtering."""

import time
from collections import deque
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

from products.pack_fire_smoke.detector import FireDetectionResult

FireStage = Literal["none", "smoldering", "growing", "flashover_risk"]


@dataclass
class _FrameSample:
    timestamp: float
    gray_small: np.ndarray
    fire_area_ratio: float
    smoke_centroid_y: float | None


@dataclass
class PhysicsTelemetry:
    """Computed physical dynamics for the current frame or stream."""

    fire_stage: FireStage
    flicker_score: float
    upward_drift_score: float
    growth_rate_pct_per_sec: float
    low_light_enhanced: bool
    false_alarm_filtered_count: int
    physics_summary_fa: str


def enhance_low_light_bgr(
    image_bgr: np.ndarray,
    brightness_threshold: float = 68.0,
) -> tuple[np.ndarray, bool]:
    """Automatically apply CLAHE contrast boost when scene brightness is low."""
    if image_bgr.size == 0:
        return image_bgr, False
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    mean_luma = float(np.mean(gray))
    if mean_luma >= brightness_threshold:
        return image_bgr, False

    lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.8, tileGridSize=(8, 8))
    l_boosted = clahe.apply(l_chan)
    merged = cv2.merge([l_boosted, a_chan, b_chan])
    enhanced = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
    return enhanced, True


def _stage_label_fa(stage: FireStage) -> str:
    mapping: dict[FireStage, str] = {
        "none": "بدون حریق",
        "smoldering": "مرحله ۱: دود اولیه (Smoldering)",
        "growing": "مرحله ۲: شعله در حال گسترش",
        "flashover_risk": "مرحله ۳: خطر گسترش بحرانی!",
    }
    return mapping[stage]


class FirePhysicsAnalyzer:
    """Evaluates flame flicker, smoke upward drift, and area growth over consecutive frames."""

    def __init__(self, history_size: int = 8) -> None:
        self._history: deque[_FrameSample] = deque(maxlen=history_size)
        self._filtered_total: int = 0

    def reset(self) -> None:
        self._history.clear()
        self._filtered_total = 0

    def evaluate(
        self,
        image_bgr: np.ndarray,
        detections: list[FireDetectionResult],
        low_light_enhanced: bool = False,
        is_stream: bool = False,
        timestamp: float | None = None,
    ) -> tuple[list[FireDetectionResult], PhysicsTelemetry]:
        now = timestamp if timestamp is not None else time.monotonic()
        h, w = image_bgr.shape[:2]
        total_px = float(max(1, w * h))

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        gray_small = cv2.resize(gray, (160, 120), interpolation=cv2.INTER_AREA)

        fire_dets = [d for d in detections if d.label_en.lower() in {"fire", "flame"}]
        smoke_dets = [d for d in detections if d.label_en.lower() == "smoke"]

        fire_area_ratio = sum(
            max(1, d.bbox_xywh[2]) * max(1, d.bbox_xywh[3])
            for d in fire_dets
            if len(d.bbox_xywh) == 4
        ) / total_px

        smoke_centroid_y: float | None = None
        if smoke_dets:
            ys = [
                (d.bbox_xywh[1] + d.bbox_xywh[3] / 2.0) / float(max(1, h))
                for d in smoke_dets
                if len(d.bbox_xywh) == 4
            ]
            if ys:
                smoke_centroid_y = sum(ys) / len(ys)

        flicker_score = 0.5 if not is_stream else 0.0
        upward_drift_score = 0.0
        growth_rate = 0.0
        filtered_now = 0
        active_detections = list(detections)

        if is_stream and len(self._history) >= 1:
            prev = self._history[-1]
            diff = cv2.absdiff(gray_small, prev.gray_small)

            if fire_dets:
                roi_diffs: list[float] = []
                for d in fire_dets:
                    if len(d.bbox_xywh) != 4:
                        continue
                    x, y, bw, bh = d.bbox_xywh
                    sx1 = max(0, int(x * 160 / max(1, w)))
                    sy1 = max(0, int(y * 120 / max(1, h)))
                    sx2 = min(160, max(sx1 + 1, int((x + bw) * 160 / max(1, w))))
                    sy2 = min(120, max(sy1 + 1, int((y + bh) * 120 / max(1, h))))
                    roi_diffs.append(float(np.mean(diff[sy1:sy2, sx1:sx2])))

                mean_roi_diff = sum(roi_diffs) / max(1, len(roi_diffs))
                area_delta = abs(fire_area_ratio - prev.fire_area_ratio) / max(
                    prev.fire_area_ratio,
                    1e-4,
                )
                raw_flicker = (mean_roi_diff / 38.0) * 0.75 + min(1.0, area_delta * 2.0) * 0.25
                flicker_score = round(min(1.0, max(0.0, raw_flicker)), 3)

                # Filter static non-flickering light traps after 3+ consecutive stream frames
                if len(self._history) >= 2 and flicker_score < 0.06:
                    kept: list[FireDetectionResult] = []
                    for d in active_detections:
                        if d.label_en.lower() in {"fire", "flame"} and d.confidence < 0.92:
                            filtered_now += 1
                        else:
                            kept.append(d)
                    active_detections = kept
                    self._filtered_total += filtered_now

            if smoke_centroid_y is not None and prev.smoke_centroid_y is not None:
                rise = prev.smoke_centroid_y - smoke_centroid_y
                if rise > 0:
                    upward_drift_score = round(min(1.0, rise * 14.0), 3)

        if is_stream and len(self._history) >= 1:
            oldest = self._history[0]
            dt = max(0.15, now - oldest.timestamp)
            if oldest.fire_area_ratio > 0 and fire_area_ratio > 0:
                raw_growth = (
                    (fire_area_ratio - oldest.fire_area_ratio)
                    / oldest.fire_area_ratio
                    * 100.0
                    / dt
                )
                growth_rate = round(max(-100.0, min(500.0, raw_growth)), 1)

        if is_stream:
            self._history.append(
                _FrameSample(
                    timestamp=now,
                    gray_small=gray_small,
                    fire_area_ratio=fire_area_ratio,
                    smoke_centroid_y=smoke_centroid_y,
                )
            )

        rem_fire = [d for d in active_detections if d.label_en.lower() in {"fire", "flame"}]
        rem_smoke = [d for d in active_detections if d.label_en.lower() == "smoke"]

        if rem_fire:
            if fire_area_ratio >= 0.20 or growth_rate >= 25.0:
                stage: FireStage = "flashover_risk"
            else:
                stage = "growing"
        elif rem_smoke:
            stage = "smoldering"
        else:
            stage = "none"

        notes: list[str] = [_stage_label_fa(stage)]
        if low_light_enhanced:
            notes.append("دید در شب فعال")
        if filtered_now > 0:
            notes.append(f"{filtered_now} نور ثابت فیلتر شد")
        elif rem_fire and is_stream:
            notes.append(f"لرزش شعله {int(flicker_score * 100)}%")
        if rem_smoke and upward_drift_score > 0:
            notes.append(f"صعود دود {int(upward_drift_score * 100)}%")

        telemetry = PhysicsTelemetry(
            fire_stage=stage,
            flicker_score=flicker_score,
            upward_drift_score=upward_drift_score,
            growth_rate_pct_per_sec=growth_rate,
            low_light_enhanced=low_light_enhanced,
            false_alarm_filtered_count=self._filtered_total,
            physics_summary_fa=" • ".join(notes),
        )
        return active_detections, telemetry
