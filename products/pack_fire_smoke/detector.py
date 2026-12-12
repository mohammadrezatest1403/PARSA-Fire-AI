"""Hybrid YOLOv8/11 ONNX + built-in colorimetric detector for Fire & Smoke."""

import base64
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort  # type: ignore[import-untyped]

FIRE_CLASSES_EN: list[str] = ["fire", "smoke"]

_LABELS_FA: dict[str, str] = {
    "fire": "آتش / شعله",
    "flame": "شعله آتش",
    "smoke": "دود",
    "spark": "جرقه",
}


@dataclass
class FireDetectionResult:
    """Single detected fire or smoke box."""

    class_id: int
    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int]


def translate_fire_label(label_en: str) -> str:
    """Translate fire/smoke class name to Persian."""
    return _LABELS_FA.get(label_en.lower().strip(), label_en)


def describe_fire_zone_fa(bbox_xywh: list[int], img_w: int, img_h: int) -> str:
    """Return Persian spatial location of the detected fire/smoke in frame."""
    if len(bbox_xywh) != 4 or img_w <= 0 or img_h <= 0:
        return "در کادر"
    x, _y, w, _h = bbox_xywh
    cx = x + w / 2.0
    if cx < img_w * 0.35:
        return "سمت چپ تصویر"
    if cx > img_w * 0.65:
        return "سمت راست تصویر"
    return "مرکز تصویر"


def _detect_builtin_flame_smoke(
    image_bgr: np.ndarray,
    conf_threshold: float = 0.35,
) -> list[FireDetectionResult]:
    """Built-in fast flame & early-smoke detector so fire detection works out of the box."""
    h, w = image_bgr.shape[:2]
    if h == 0 or w == 0:
        return []

    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    ycrcb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2YCrCb)

    hue = hsv[:, :, 0]
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]
    cr = ycrcb[:, :, 1].astype(np.int16)
    cb = ycrcb[:, :, 2].astype(np.int16)

    flame_mask: np.ndarray = (
        ((hue <= 28) | (hue >= 170))
        & (sat >= 135)
        & (val >= 190)
        & ((cr - cb) >= 28)
    ).astype(np.uint8) * 255

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    flame_mask = np.asarray(
        cv2.morphologyEx(flame_mask, cv2.MORPH_OPEN, kernel),
        dtype=np.uint8,
    )
    flame_mask = np.asarray(
        cv2.morphologyEx(flame_mask, cv2.MORPH_DILATE, kernel),
        dtype=np.uint8,
    )

    contours, _ = cv2.findContours(flame_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = max(64.0, (w * h) * 0.0025)
    results: list[FireDetectionResult] = []

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        roi_val = float(np.mean(val[y : y + bh, x : x + bw]))
        roi_sat = float(np.mean(sat[y : y + bh, x : x + bw]))
        area_bonus = min(0.18, (area / float(w * h)) * 1.5)
        raw_conf = 0.52 + (roi_val / 255.0) * 0.16 + (roi_sat / 255.0) * 0.12 + area_bonus
        conf = round(min(0.96, raw_conf), 3)
        if conf < conf_threshold:
            continue
        results.append(
            FireDetectionResult(
                class_id=0,
                label_en="fire",
                label_fa=translate_fire_label("fire"),
                confidence=conf,
                bbox_xywh=[int(x), int(y), int(bw), int(bh)],
            )
        )

    # Detect low-saturation gray/white smoke plumes (both alongside flame and early smoldering)
    smoke_mask: np.ndarray = ((sat <= 38) & (val >= 145) & (val <= 225)).astype(np.uint8) * 255
    smoke_mask = np.asarray(
        cv2.morphologyEx(smoke_mask, cv2.MORPH_OPEN, kernel),
        dtype=np.uint8,
    )
    s_contours, _ = cv2.findContours(smoke_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    smoke_min_area = min_area * (2.0 if results else 3.2)
    for cnt in s_contours:
        area = cv2.contourArea(cnt)
        if area < smoke_min_area:
            continue
        sx, sy, sbw, sbh = cv2.boundingRect(cnt)
        # Exclude full-frame uniform gray walls (coverage > 65% of entire frame)
        if (sbw * sbh) > (w * h * 0.65):
            continue
        conf = round(min(0.86, 0.50 + (area / float(w * h)) * 1.4), 3)
        if conf >= conf_threshold:
            results.append(
                FireDetectionResult(
                    class_id=1,
                    label_en="smoke",
                    label_fa=translate_fire_label("smoke"),
                    confidence=conf,
                    bbox_xywh=[int(sx), int(sy), int(sbw), int(sbh)],
                )
            )
            break

    results.sort(key=lambda item: item.confidence, reverse=True)
    return results[:10]


class FireSmokeDetector:
    """Runs specialized fire/smoke YOLO ONNX models with built-in flame/smoke fallback."""

    def __init__(self, models_dir: str | Path, prefer_gpu: bool = False) -> None:
        self.models_dir = Path(models_dir)
        self.prefer_gpu = prefer_gpu
        self._sessions: dict[str, ort.InferenceSession] = {}

    def is_model_available(self, filename: str) -> bool:
        return (self.models_dir / filename).is_file()

    def _get_session(self, model_path: Path) -> ort.InferenceSession:
        key = str(model_path.resolve())
        if key not in self._sessions:
            providers = (
                ["CUDAExecutionProvider", "CPUExecutionProvider"]
                if self.prefer_gpu
                else ["CPUExecutionProvider"]
            )
            self._sessions[key] = ort.InferenceSession(key, providers=providers)
        return self._sessions[key]

    def _run_onnx_yolo(
        self,
        model_path: Path,
        image_bgr: np.ndarray,
        conf_threshold: float,
    ) -> list[FireDetectionResult]:
        session = self._get_session(model_path)
        inp_meta = session.get_inputs()[0]
        inp_h = int(inp_meta.shape[2]) if len(inp_meta.shape) >= 4 else 640
        inp_w = int(inp_meta.shape[3]) if len(inp_meta.shape) >= 4 else 640

        orig_h, orig_w = image_bgr.shape[:2]
        resized = cv2.resize(image_bgr, (inp_w, inp_h))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        blob = np.transpose(rgb, (2, 0, 1))[np.newaxis, ...]

        outputs = session.run(None, {inp_meta.name: blob})
        preds = np.squeeze(outputs[0])
        if preds.ndim != 2:
            return []
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T

        if preds.shape[1] < 5:
            return []

        boxes_xywh: list[list[int]] = []
        scores: list[float] = []
        class_ids: list[int] = []

        scale_x = orig_w / float(inp_w)
        scale_y = orig_h / float(inp_h)

        for row in preds:
            cls_scores = row[4:]
            cls_id = int(np.argmax(cls_scores))
            conf = float(cls_scores[cls_id])
            if conf < conf_threshold:
                continue
            cx, cy, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
            x1 = int((cx - bw / 2.0) * scale_x)
            y1 = int((cy - bh / 2.0) * scale_y)
            w_box = int(bw * scale_x)
            h_box = int(bh * scale_y)
            boxes_xywh.append([max(0, x1), max(0, y1), max(1, w_box), max(1, h_box)])
            scores.append(conf)
            class_ids.append(cls_id)

        if not boxes_xywh:
            return []

        indices = cv2.dnn.NMSBoxes(boxes_xywh, scores, conf_threshold, 0.45)
        results: list[FireDetectionResult] = []
        for idx in np.array(indices).flatten().tolist():
            cid = class_ids[idx]
            label_en = FIRE_CLASSES_EN[cid] if cid < len(FIRE_CLASSES_EN) else f"class_{cid}"
            results.append(
                FireDetectionResult(
                    class_id=cid,
                    label_en=label_en,
                    label_fa=translate_fire_label(label_en),
                    confidence=round(scores[idx], 3),
                    bbox_xywh=boxes_xywh[idx],
                )
            )
        return results

    def detect(
        self,
        image_bgr: np.ndarray,
        model_id: str | None,
        filename: str | None,
        conf_threshold: float = 0.35,
    ) -> tuple[list[FireDetectionResult], str]:
        if model_id is not None and filename is not None and self.is_model_available(filename):
            hits = self._run_onnx_yolo(
                model_path=self.models_dir / filename,
                image_bgr=image_bgr,
                conf_threshold=conf_threshold,
            )
            return hits, "onnx_fire_yolo"

        hits = _detect_builtin_flame_smoke(image_bgr, conf_threshold=conf_threshold)
        return hits, "builtin_fire_sensor"


def render_fire_alert_image_b64(
    image_bgr: np.ndarray,
    detections: list[FireDetectionResult],
    alert_level: str,
) -> str:
    """Render red/amber fire & smoke alert boxes and status banner onto JPEG data URL."""
    canvas = image_bgr.copy()
    h, w = canvas.shape[:2]
    thickness = max(2, int(round(min(w, h) / 240)))
    font_scale = max(0.55, min(w, h) / 850.0)

    for idx, det in enumerate(detections, start=1):
        if len(det.bbox_xywh) != 4:
            continue
        x, y, bw, bh = det.bbox_xywh
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(w - 1, x + bw)
        y2 = min(h - 1, y + bh)

        is_fire = det.label_en.lower() in {"fire", "flame"}
        color = (38, 38, 239) if is_fire else (11, 158, 245)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thickness + 1)

        tag = f"#{idx} {det.label_en.upper()} {int(det.confidence * 100)}%"
        (tw, th), baseline = cv2.getTextSize(
            tag,
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            max(1, thickness),
        )
        top = max(0, y1 - th - baseline - 8)
        bottom = top + th + baseline + 8
        right = min(w - 1, x1 + tw + 12)
        cv2.rectangle(canvas, (x1, top), (right, bottom), color, -1)
        cv2.putText(
            canvas,
            tag,
            (x1 + 6, bottom - baseline - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            (255, 255, 255),
            max(1, thickness),
            cv2.LINE_AA,
        )

    banner_color = (
        (38, 38, 239)
        if alert_level == "critical"
        else ((11, 158, 245) if alert_level == "warning" else (129, 185, 16))
    )
    banner_text = (
        "CRITICAL: FIRE DETECTED!"
        if alert_level == "critical"
        else ("WARNING: SMOKE DETECTED" if alert_level == "warning" else "STATUS: SAFE (NO FIRE)")
    )
    cv2.rectangle(canvas, (0, 0), (w, 34), banner_color, -1)
    cv2.putText(
        canvas,
        banner_text,
        (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )

    ok, encoded = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        return ""
    b64 = base64.b64encode(encoded.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"
