"""YOLOv8 ONNX object detector built on PARSA Core inference and pipeline."""

from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from parsa_core.inference import ONNXInferenceEngine
from parsa_core.pipeline import preprocess_to_nchw
from products.pack_vision_qa.labels_fa import get_class_name_en, translate_label_fa


class YoloDetection(BaseModel):
    """Single decoded object detection result."""

    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int]


def decode_yolov8_output(
    raw_output: np.ndarray,
    conf_threshold: float = 0.35,
    iou_threshold: float = 0.45,
    num_classes: int = 80,
) -> list[YoloDetection]:
    """Decode standard YOLOv8 ONNX output tensor of shape (1, 4 + num_classes, N)."""
    preds = np.squeeze(raw_output, axis=0)
    if preds.ndim != 2:
        return []

    expected_channels = 4 + num_classes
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

    detections: list[YoloDetection] = []
    for idx in np.asarray(indices).flatten():
        label_en = get_class_name_en(class_ids[int(idx)])
        detections.append(
            YoloDetection(
                label_en=label_en,
                label_fa=translate_label_fa(label_en),
                confidence=round(confidences[int(idx)], 3),
                bbox_xywh=boxes_xywh[int(idx)],
            )
        )
    return detections


class YoloV8ONNXDetector:
    """Lazy-loading YOLOv8 ONNX detector using Core's ONNXInferenceEngine."""

    def __init__(self, model_path: str | Path, prefer_gpu: bool = False) -> None:
        self.model_path = Path(model_path)
        self._engine = ONNXInferenceEngine(self.model_path, prefer_gpu=prefer_gpu)

    @property
    def is_available(self) -> bool:
        return self.model_path.is_file()

    def detect(
        self,
        image_bgr: np.ndarray,
        conf_threshold: float = 0.35,
    ) -> list[YoloDetection]:
        if not self._engine.is_loaded:
            self._engine.load()
        tensor = preprocess_to_nchw(image_bgr, target_size=(640, 640), normalize=True)
        outputs = self._engine.predict({"images": tensor})
        first_tensor = next(iter(outputs.values()))
        return decode_yolov8_output(first_tensor, conf_threshold=conf_threshold)
