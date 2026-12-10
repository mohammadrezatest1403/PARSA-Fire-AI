"""Reference Pack implementation: pack_vision_qa (Persian Vision QA)."""

import time
from pathlib import Path
from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from parsa_core.config import settings
from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType
from parsa_core.pipeline import decode_image_bytes
from pydantic import BaseModel

from products.pack_vision_qa.yolo_onnx import YoloV8ONNXDetector


class DetectedObject(BaseModel):
    """A single detected object with English and Persian labels."""

    label_en: str
    label_fa: str
    confidence: float


class VisionQAInput(BaseModel):
    """Input metadata schema for Vision QA."""

    question: str = "در این تصویر چه می‌بینی؟"


class VisionQAOutput(BaseModel):
    """Structured Persian Vision QA response."""

    pack_id: str
    question: str
    answer_fa: str
    image_width: int
    image_height: int
    detected_objects: list[DetectedObject]
    inference_mode: str
    elapsed_ms: float


def _build_persian_answer(
    question: str,
    width: int,
    height: int,
    brightness: float,
    objects: list[DetectedObject],
    has_model: bool,
) -> str:
    """Generate a clear Persian response based on image stats and detected objects."""
    lighting = "روشن" if brightness >= 140 else ("تاریک" if brightness < 70 else "متعادل")
    if objects:
        names = "، ".join(f"{obj.label_fa} ({int(obj.confidence * 100)}%)" for obj in objects)
        return (
            f"پاسخ به «{question}»: در این تصویر ({width}x{height} پیکسل، نور {lighting}) "
            f"موارد زیر شناسایی شد: {names}."
        )
    if has_model:
        return (
            f"پاسخ به «{question}»: تصویر ({width}x{height} پیکسل، نور {lighting}) با مدل "
            "YOLOv8 بررسی شد اما شیء مشخصی با اطمینان کافی یافت نشد."
        )
    return (
        f"پاسخ به «{question}»: تصویر با ابعاد {width}x{height} پیکسل و نور {lighting} "
        "دریافت و تحلیل پایه شد. برای تشخیص دقیق اشیا، فایل مدل yolov8n.onnx را "
        "در پوشه models/pack_vision_qa قرار دهید."
    )


class VisionQAPack(PackInterface):
    """Reference capability pack proving the Base + Pack + Edition architecture."""

    pack_id = "pack_vision_qa"
    name = "پرسش و پاسخ بینایی فارسی (Vision QA)"
    version = "0.2.0"
    task_type = TaskType.QA
    supported_editions = [Edition.FREE, Edition.PRO]
    input_schema = VisionQAInput
    output_schema = VisionQAOutput
    model_requirements = [
        ModelSpec(
            model_id="yolov8n-detector",
            filename="yolov8n.onnx",
            pack_id="pack_vision_qa",
            version="8.0.0",
        ),
    ]

    def __init__(self) -> None:
        model_path = Path(settings.models_dir) / self.pack_id / "yolov8n.onnx"
        self._detector = YoloV8ONNXDetector(model_path=model_path, prefer_gpu=False)

    def create_router(self, free_vs_pro_gate: EditionGateFn) -> APIRouter:
        router = APIRouter()

        @router.post("/analyze", response_model=VisionQAOutput)
        async def analyze_image(
            image: Annotated[UploadFile, File()],
            question: Annotated[str, Form()] = "در این تصویر چه می‌بینی؟",
        ) -> VisionQAOutput:
            start = time.perf_counter()
            raw_bytes = await image.read()
            try:
                img_bgr = decode_image_bytes(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            height, width = img_bgr.shape[:2]
            brightness = float(np.mean(img_bgr))
            detected: list[DetectedObject] = []
            has_model = self._detector.is_available

            if has_model:
                yolo_hits = self._detector.detect(img_bgr)
                detected = [
                    DetectedObject(
                        label_en=hit.label_en,
                        label_fa=hit.label_fa,
                        confidence=hit.confidence,
                    )
                    for hit in yolo_hits
                ]
                inference_mode = "onnx_yolov8"
            else:
                inference_mode = "fallback_no_model"

            answer_fa = _build_persian_answer(
                question=question,
                width=width,
                height=height,
                brightness=brightness,
                objects=detected,
                has_model=has_model,
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

            return VisionQAOutput(
                pack_id=self.pack_id,
                question=question,
                answer_fa=answer_fa,
                image_width=width,
                image_height=height,
                detected_objects=detected,
                inference_mode=inference_mode,
                elapsed_ms=elapsed_ms,
            )

        @router.post("/analyze-pro")
        async def analyze_pro() -> dict[str, str]:
            if not free_vs_pro_gate(self.pack_id, Edition.PRO):
                raise HTTPException(
                    status_code=403,
                    detail="این قابلیت مخصوص نسخه Pro پک Vision QA است.",
                )
            return {"status": "pro_ready"}

        return router


def create_pack() -> PackInterface:
    """Factory function discovered dynamically by Core's PackLoader."""
    return VisionQAPack()
