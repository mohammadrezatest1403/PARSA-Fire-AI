"""High-realism synthetic Fire, Early Smoke, and False-Alarm Lab Scenario Generator."""

import math
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

LabScenario = Literal["night_fire", "early_smoke", "false_alarm_lamp", "safe_room"]


def generate_lab_frame_bgr(
    scenario: LabScenario,
    step: int = 0,
    width: int = 640,
    height: int = 360,
) -> np.ndarray:
    """Render a deterministic realistic BGR frame for testing fire, smoke, and false alarms."""
    if scenario == "night_fire":
        # Dark warehouse scene (luma ~ 18) with flickering expanding flame + rising smoke
        frame = np.full((height, width, 3), (16, 17, 22), dtype=np.uint8)
        # Subtle warehouse shelf silhouettes
        cv2.rectangle(frame, (40, 60), (170, 330), (24, 26, 32), 2)
        cv2.rectangle(frame, (470, 60), (600, 330), (24, 26, 32), 2)

        cx = width // 2 + int(math.sin(step * 1.7) * 14)
        cy = int(height * 0.64) - (step % 4) * 4
        scale = 1.0 + min(0.45, (step % 5) * 0.11)
        rx = int(42 * scale + (step % 2) * 8)
        ry = int(58 * scale + ((step + 1) % 2) * 11)

        # Rising smoke plume above the flame
        smoke_y = max(55, cy - ry - 48 - (step % 4) * 6)
        cv2.ellipse(frame, (cx - 8, smoke_y), (rx + 18, 42), 0, 0, 360, (175, 175, 180), -1)

        # Outer red-orange flame & inner hot yellow-white core (BGR)
        cv2.ellipse(frame, (cx, cy), (rx, ry), 0, 0, 360, (22, 128, 255), -1)
        cv2.ellipse(
            frame,
            (cx, cy + 8),
            (max(12, rx // 2), max(16, ry // 2)),
            0,
            0,
            360,
            (55, 235, 255),
            -1,
        )
        return frame

    if scenario == "early_smoke":
        # Industrial electrical cabinet with rising early white-gray smoke (no open flame yet)
        frame = np.full((height, width, 3), (92, 106, 118), dtype=np.uint8)
        cv2.rectangle(frame, (220, 130), (420, 340), (70, 82, 95), -1)
        cv2.rectangle(frame, (220, 130), (420, 340), (45, 55, 65), 3)

        # Smoke drifts upward as step increases so upward_drift_score triggers
        drift_up = min(95, step * 18)
        cy = max(65, 195 - drift_up)
        rx = 52 + (step % 4) * 6
        ry = 44 + (step % 3) * 5
        cv2.ellipse(frame, (320, cy), (rx, ry), 0, 0, 360, (186, 186, 190), -1)
        cv2.ellipse(
            frame,
            (335, max(45, cy - 28)),
            (rx - 10, ry - 8),
            0,
            0,
            360,
            (198, 198, 202),
            -1,
        )
        return frame

    if scenario == "false_alarm_lamp":
        # Static non-flickering warm orange ceiling lamp / sunset glare (hard negative trap)
        frame = np.full((height, width, 3), (45, 50, 58), dtype=np.uint8)
        cv2.circle(frame, (150, 95), 34, (24, 152, 248), -1)
        cv2.circle(frame, (150, 95), 18, (48, 210, 255), -1)
        return frame

    # safe_room
    frame = np.full((height, width, 3), (168, 142, 118), dtype=np.uint8)
    cv2.rectangle(frame, (120, 90), (520, 300), (148, 125, 102), 2)
    return frame


def export_test_samples_bundle(output_dir: str | Path = "test_samples") -> list[Path]:
    """Write ready-to-test JPEG photos and an AVI fire video to disk for manual UI testing."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    photo_cases: list[tuple[str, LabScenario, int]] = [
        ("01_night_warehouse_fire.jpg", "night_fire", 2),
        ("02_electrical_panel_early_smoke.jpg", "early_smoke", 2),
        ("03_static_orange_lamp_trap.jpg", "false_alarm_lamp", 0),
        ("04_safe_room_baseline.jpg", "safe_room", 0),
    ]
    for filename, scen, stp in photo_cases:
        img = generate_lab_frame_bgr(scen, step=stp)
        target = out / filename
        cv2.imwrite(str(target), img)
        created.append(target)

    # Create a 12-frame growing fire video clip for RTSP/video polling tests
    video_path = out / "05_growing_warehouse_fire.avi"
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
    writer = cv2.VideoWriter(str(video_path), fourcc, 4.0, (640, 360))
    for i in range(12):
        scen_step: LabScenario = "safe_room" if i < 3 else "night_fire"
        writer.write(generate_lab_frame_bgr(scen_step, step=i))
    writer.release()
    created.append(video_path)

    return created
