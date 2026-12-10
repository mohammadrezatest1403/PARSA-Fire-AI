"""Shared Multi-YOLO ONNX decoder and engine for all vision capability packs."""

from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from parsa_core.inference.pool import InferenceEnginePool


class YoloDetectionResult(BaseModel):
    """Single decoded object detection result from any YOLO ONNX model."""

    class_id: int
    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int]


def decode_yolo_tensor(
    raw_output: np.ndarray,
    class_names_en: list[str],
    translate_fn: Callable[[str], str] | None = None,
    conf_threshold: float = 0.35,
    iou_threshold: float = 0.45,
) -> list[YoloDetectionResult]:
    """Decode standard YOLOv8/YOLO11 ONNX output tensor of shape (1, 4 + C, N)."""
    preds = np.squeeze(raw_output, axis=0)
    if preds.ndim != 2:
        return []

    expected_channels = 4 + len(class_names_en)
    if preds.shape[0] == expected_channels and preds.shape[1] != expected_channels:
        preds = preds.T
    elif preds.shape[0] < preds.shape[1]:
        preds = preds.T

    if preds.shape[1] <= 4:
        return []

    boxes_xywh: list[list[int]] = []
    confidences: list[float] = []
    class_ids: list[int] = []

    for row in preds:
        class_scores = row[4:]
        class_id = int(np.argmax(class_scores))
        confidence = float(class_scores[class_id])
        if confidence < conf_threshold:
            continue

        cx, cy, w, h = row[0], row[1], row[2], row[3]
        x = int(cx - w / 2)
        y = int(cy - h / 2)
        boxes_xywh.append([x, y, int(w), int(h)])
        confidences.append(confidence)
        class_ids.append(class_id)

    if not boxes_xywh:
        return []

    indices = cv2.dnn.NMSBoxes(boxes_xywh, confidences, conf_threshold, iou_threshold)
    if len(indices) == 0:
        return []

    results: list[YoloDetectionResult] = []
    for idx in np.asarray(indices).flatten():
        cid = class_ids[int(idx)]
        label_en = class_names_en[cid] if 0 <= cid < len(class_names_en) else f"class_{cid}"
        label_fa = translate_fn(label_en) if translate_fn is not None else label_en
        results.append(
            YoloDetectionResult(
                class_id=cid,
                label_en=label_en,
                label_fa=label_fa,
                confidence=round(confidences[int(idx)], 3),
                bbox_xywh=boxes_xywh[int(idx)],
            )
        )
    return results


class MultiYoloEngine:
    """Runs detection across multiple registered YOLO ONNX models using an engine pool."""

    def __init__(self, pool: InferenceEnginePool | None = None) -> None:
        self.pool = pool or InferenceEnginePool(max_loaded_models=4)

    def detect(
        self,
        model_id: str,
        model_path: str | Path,
        image_bgr: np.ndarray,
        class_names_en: list[str],
        translate_fn: Callable[[str], str] | None = None,
        input_size: tuple[int, int] = (640, 640),
        conf_threshold: float = 0.35,
        iou_threshold: float = 0.45,
        prefer_gpu: bool = False,
    ) -> list[YoloDetectionResult]:
        """Preprocess image, run the selected YOLO ONNX model, and decode detections."""
        from parsa_core.pipeline import preprocess_to_nchw

        engine = self.pool.get_or_load(
            model_id=model_id,
            model_path=model_path,
            prefer_gpu=prefer_gpu,
        )
        tensor = preprocess_to_nchw(image_bgr, target_size=input_size, normalize=True)
        outputs = engine.predict({"images": tensor})
        first_tensor = next(iter(outputs.values()))
        return decode_yolo_tensor(
            raw_output=first_tensor,
            class_names_en=class_names_en,
            translate_fn=translate_fn,
            conf_threshold=conf_threshold,
            iou_threshold=iou_threshold,
        )
