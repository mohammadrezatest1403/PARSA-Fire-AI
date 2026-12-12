"""Tests for spatio-temporal fire physics, low-light CLAHE, and static light rejection."""

import cv2
import numpy as np

from products.pack_fire_smoke.detector import FireDetectionResult
from products.pack_fire_smoke.physics import FirePhysicsAnalyzer, enhance_low_light_bgr


def test_low_light_clahe_activates_only_on_dark_frames() -> None:
    bright = np.full((120, 160, 3), 150, dtype=np.uint8)
    _, boosted_bright = enhance_low_light_bgr(bright)
    assert boosted_bright is False

    dark = np.full((120, 160, 3), 24, dtype=np.uint8)
    enhanced, boosted_dark = enhance_low_light_bgr(dark)
    assert boosted_dark is True
    assert enhanced.shape == dark.shape


def test_static_light_rejected_while_flickering_flame_confirmed() -> None:
    analyzer = FirePhysicsAnalyzer(history_size=6)
    static_frame = np.full((240, 320, 3), (20, 20, 25), dtype=np.uint8)
    cv2.circle(static_frame, (160, 120), 30, (20, 150, 255), -1)

    det = FireDetectionResult(
        class_id=0,
        label_en="fire",
        label_fa="آتش / شعله",
        confidence=0.78,
        bbox_xywh=[130, 90, 60, 60],
    )

    # 3 identical frames -> static light source rejected on frame 3
    for idx in range(3):
        filtered, tel = analyzer.evaluate(
            image_bgr=static_frame,
            detections=[det],
            is_stream=True,
            timestamp=10.0 + idx * 0.5,
        )
    assert len(filtered) == 0
    assert tel.false_alarm_filtered_count >= 1
    assert tel.fire_stage == "none"

    # Now simulate flickering expanding flame -> confirmed with positive growth rate
    analyzer.reset()
    for step, radius in enumerate((25, 36, 48)):
        flame_frame = np.full((240, 320, 3), (20, 20, 25), dtype=np.uint8)
        cv2.circle(flame_frame, (160, 120), radius, (20, 140 + step * 30, 255), -1)
        growing_det = FireDetectionResult(
            class_id=0,
            label_en="fire",
            label_fa="آتش / شعله",
            confidence=0.88,
            bbox_xywh=[160 - radius, 120 - radius, radius * 2, radius * 2],
        )
        filtered_f, tel_f = analyzer.evaluate(
            image_bgr=flame_frame,
            detections=[growing_det],
            is_stream=True,
            timestamp=20.0 + step * 0.5,
        )
    assert len(filtered_f) == 1
    assert tel_f.flicker_score > 0.1
    assert tel_f.growth_rate_pct_per_sec > 0.0
    assert tel_f.fire_stage in {"growing", "flashover_risk"}
