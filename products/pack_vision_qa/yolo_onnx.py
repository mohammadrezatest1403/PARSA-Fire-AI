"""YOLOv8/YOLO11 ONNX multi-model detector built on PARSA Core inference."""

from pathlib import Path

import numpy as np
from parsa_core.inference import MultiYoloEngine, decode_yolo_tensor
from pydantic import BaseModel

from products.pack_vision_qa.labels_fa import (
    COCO_CLASSES_EN,
    translate_label_fa,
)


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
    """Decode standard YOLOv8/YOLO11 ONNX output tensor of shape (1, 4 + num_classes, N)."""
    class_list = (
        COCO_CLASSES_EN
        if num_classes == len(COCO_CLASSES_EN)
        else [f"class_{i}" for i in range(num_classes)]
    )
    decoded = decode_yolo_tensor(
        raw_output=raw_output,
        class_names_en=class_list,
        translate_fn=translate_label_fa,
        conf_threshold=conf_threshold,
        iou_threshold=iou_threshold,
    )
    return [
        YoloDetection(
            label_en=item.label_en,
            label_fa=item.label_fa,
            confidence=item.confidence,
            bbox_xywh=item.bbox_xywh,
        )
        for item in decoded
    ]


class MultiYoloVisionDetector:
    """Selects and executes among multiple registered YOLO ONNX models."""

    def __init__(self, models_dir: str | Path, prefer_gpu: bool = False) -> None:
        self.models_dir = Path(models_dir)
        self.prefer_gpu = prefer_gpu
        self._engine = MultiYoloEngine()

    def is_model_available(self, filename: str) -> bool:
        return (self.models_dir / filename).is_file()

    def detect_with_model(
        self,
        model_id: str,
        filename: str,
        image_bgr: np.ndarray,
        conf_threshold: float = 0.35,
    ) -> list[YoloDetection]:
        model_path = self.models_dir / filename
        decoded = self._engine.detect(
            model_id=model_id,
            model_path=model_path,
            image_bgr=image_bgr,
            class_names_en=COCO_CLASSES_EN,
            translate_fn=translate_label_fa,
            conf_threshold=conf_threshold,
            prefer_gpu=self.prefer_gpu,
        )
        return [
            YoloDetection(
                label_en=item.label_en,
                label_fa=item.label_fa,
                confidence=item.confidence,
                bbox_xywh=item.bbox_xywh,
            )
            for item in decoded
        ]
