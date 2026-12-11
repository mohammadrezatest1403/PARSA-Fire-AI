"""Draw bounding boxes and indexed confidence badges onto detected images."""

import base64

import cv2
import numpy as np

from products.pack_vision_qa.yolo_onnx import YoloDetection

PALETTE_BGR: list[tuple[int, int, int]] = [
    (248, 189, 56),   # Cyan
    (247, 85, 168),   # Purple
    (129, 185, 16),   # Emerald
    (11, 158, 245),   # Amber
    (113, 113, 248),  # Coral
]


def render_annotated_image_b64(
    image_bgr: np.ndarray,
    detections: list[YoloDetection],
) -> str:
    """Render bounding boxes and indexed badges on image and return JPEG data URL."""
    canvas = image_bgr.copy()
    h, w = canvas.shape[:2]
    thickness = max(2, int(round(min(w, h) / 280)))
    font_scale = max(0.5, min(w, h) / 900.0)

    for idx, det in enumerate(detections, start=1):
        if len(det.bbox_xywh) != 4:
            continue
        x, y, bw, bh = det.bbox_xywh
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(w - 1, x + bw)
        y2 = min(h - 1, y + bh)
        color = PALETTE_BGR[(idx - 1) % len(PALETTE_BGR)]

        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thickness)

        tag = f"#{idx} {det.label_en} {int(det.confidence * 100)}%"
        (tw, th), baseline = cv2.getTextSize(
            tag,
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            max(1, thickness - 1),
        )
        label_top = max(0, y1 - th - baseline - 8)
        label_bottom = label_top + th + baseline + 8
        label_right = min(w - 1, x1 + tw + 10)

        cv2.rectangle(canvas, (x1, label_top), (label_right, label_bottom), color, -1)
        cv2.putText(
            canvas,
            tag,
            (x1 + 5, label_bottom - baseline - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            (15, 23, 42),
            max(1, thickness - 1),
            cv2.LINE_AA,
        )

    ok, encoded = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        return ""
    b64 = base64.b64encode(encoded.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"
