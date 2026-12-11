"""Reference Pack implementation: pack_vision_qa with Multi-YOLO & Visual Aesthetics."""

import time
from collections import Counter
from pathlib import Path
from typing import Annotated

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from parsa_core.config import settings
from parsa_core.hardware import detect_hardware
from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType
from parsa_core.pipeline import decode_image_bytes
from pydantic import BaseModel, Field

from products.pack_vision_qa.annotator import render_annotated_image_b64
from products.pack_vision_qa.yolo_onnx import MultiYoloVisionDetector


class DetectedObject(BaseModel):
    """A single detected object with English/Persian labels and bounding box."""

    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int] = Field(default_factory=list)


class VisionQAModelOption(BaseModel):
    """Describes a registered YOLO model option inside pack_vision_qa."""

    model_id: str
    filename: str
    tier: str
    description_fa: str
    installed: bool


class VisionQAInput(BaseModel):
    """Input metadata schema for Vision QA."""

    question: str = "در این تصویر چه می‌بینی؟"
    model_id: str = "auto"


class VisionQAOutput(BaseModel):
    """Structured Persian Vision QA response with annotated image and visual telemetry."""

    pack_id: str
    question: str
    answer_fa: str
    image_width: int
    image_height: int
    lighting_status: str = "متعادل"
    color_tone_fa: str = "طبیعی"
    sharpness_status: str = "واضح"
    detected_objects: list[DetectedObject]
    annotated_image_b64: str | None = None
    inference_mode: str
    selected_model_id: str | None = None
    elapsed_ms: float


class ProVisionReport(BaseModel):
    """Detailed analytical report unlocked exclusively in Pro edition."""

    pack_id: str
    edition: str
    total_objects: int
    counts_by_label_fa: dict[str, int]
    average_confidence: float
    lighting_status: str
    resolution: str
    selected_model_id: str | None
    executive_summary_fa: str
    report_text_fa: str
    elapsed_ms: float


def _analyze_visual_aesthetics(img_bgr: np.ndarray) -> tuple[str, str, str]:
    """Compute lighting, color tone, and sharpness labels in Persian."""
    brightness = float(np.mean(img_bgr))
    if brightness >= 140:
        lighting = "روشن"
    elif brightness < 70:
        lighting = "تاریک"
    else:
        lighting = "متعادل"

    mean_b, _mean_g, mean_r = [float(v) for v in cv2.mean(img_bgr)[:3]]
    if mean_r - mean_b > 18:
        color_tone = "گرم (مایل به زرد و نارنجی)"
    elif mean_b - mean_r > 18:
        color_tone = "سرد (مایل به آبی)"
    else:
        color_tone = "متعادل و طبیعی"

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness = "واضح و شارپ" if lap_var >= 85.0 else "کمی نرم یا کم‌جزئیات"
    return lighting, color_tone, sharpness


def _build_persian_answer(
    question: str,
    width: int,
    height: int,
    lighting: str,
    objects: list[DetectedObject],
    selected_model: str | None,
) -> str:
    """Generate a clear Persian response based on image stats and detected objects."""
    if objects:
        names = "، ".join(
            f"#{idx} {obj.label_fa} ({int(obj.confidence * 100)}%)"
            for idx, obj in enumerate(objects, start=1)
        )
        return (
            f"پاسخ به «{question}» با مدل {selected_model}: در این تصویر "
            f"({width}x{height} پیکسل، نور {lighting}) موارد زیر شناسایی شد: {names}."
        )
    if selected_model is not None:
        return (
            f"پاسخ به «{question}»: تصویر ({width}x{height} پیکسل، نور {lighting}) با مدل "
            f"{selected_model} بررسی شد اما شیء مشخصی با اطمینان کافی یافت نشد."
        )
    return (
        f"پاسخ به «{question}»: تصویر با ابعاد {width}x{height} پیکسل و نور {lighting} "
        "دریافت و تحلیل پایه شد. برای تشخیص دقیق اشیا، مدل yolov8n.onnx را نصب کنید."
    )


class VisionQAPack(PackInterface):
    """Reference capability pack with Free standard analysis and Pro analytical reporting."""

    pack_id = "pack_vision_qa"
    name = "پرسش و پاسخ بینایی فارسی (Vision QA)"
    version = "1.2.0"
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
            task_family="object_detection",
            tier="free",
            description_fa="YOLOv8 Nano — سریع و سبک (نسخه رایگان)",
        ),
        ModelSpec(
            model_id="yolo11n-detector",
            filename="yolo11n.onnx",
            pack_id="pack_vision_qa",
            version="11.0.0",
            task_family="object_detection",
            tier="free",
            description_fa="YOLO11 Nano — نسل جدید سبک (نسخه رایگان)",
        ),
        ModelSpec(
            model_id="yolov8s-detector",
            filename="yolov8s.onnx",
            pack_id="pack_vision_qa",
            version="8.0.0",
            task_family="object_detection",
            tier="pro",
            description_fa="YOLOv8 Small — دقت بالا (نسخه Pro)",
        ),
        ModelSpec(
            model_id="yolo11s-detector",
            filename="yolo11s.onnx",
            pack_id="pack_vision_qa",
            version="11.0.0",
            task_family="object_detection",
            tier="pro",
            description_fa="YOLO11 Small — بالاترین دقت تشخیص اشیا (نسخه Pro)",
        ),
    ]

    def __init__(self) -> None:
        pack_models_dir = Path(settings.models_dir) / self.pack_id
        prefer_gpu = detect_hardware().recommended_device == "cuda"
        self._detector = MultiYoloVisionDetector(
            models_dir=pack_models_dir,
            prefer_gpu=prefer_gpu,
        )
        self._spec_map: dict[str, ModelSpec] = {
            spec.model_id: spec for spec in self.model_requirements
        }

    def _resolve_model(
        self,
        requested_model_id: str | None,
        free_vs_pro_gate: EditionGateFn,
    ) -> ModelSpec | None:
        if requested_model_id and requested_model_id != "auto":
            spec = self._spec_map.get(requested_model_id)
            if spec is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"مدل '{requested_model_id}' در این پک ثبت نشده است.",
                )
            if spec.tier == "pro" and not free_vs_pro_gate(self.pack_id, Edition.PRO):
                raise HTTPException(
                    status_code=403,
                    detail=f"استفاده از مدل دقیق «{spec.model_id}» نیازمند لایسنس Pro است.",
                )
            if not self._detector.is_model_available(spec.filename):
                raise HTTPException(
                    status_code=404,
                    detail=f"فایل مدل '{spec.filename}' روی دیسک نصب نشده است.",
                )
            return spec

        has_pro = free_vs_pro_gate(self.pack_id, Edition.PRO)
        priority_ids = [
            "yolo11s-detector",
            "yolov8s-detector",
            "yolo11n-detector",
            "yolov8n-detector",
        ]
        for mid in priority_ids:
            spec = self._spec_map[mid]
            if spec.tier == "pro" and not has_pro:
                continue
            if self._detector.is_model_available(spec.filename):
                return spec
        return None

    def create_router(self, free_vs_pro_gate: EditionGateFn) -> APIRouter:
        router = APIRouter()

        @router.get("/models", response_model=list[VisionQAModelOption])
        async def list_pack_models() -> list[VisionQAModelOption]:
            return [
                VisionQAModelOption(
                    model_id=spec.model_id,
                    filename=spec.filename,
                    tier=spec.tier,
                    description_fa=spec.description_fa,
                    installed=self._detector.is_model_available(spec.filename),
                )
                for spec in self.model_requirements
            ]

        @router.post("/analyze", response_model=VisionQAOutput)
        async def analyze_image(
            image: Annotated[UploadFile, File()],
            question: Annotated[str, Form()] = "در این تصویر چه می‌بینی؟",
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
        ) -> VisionQAOutput:
            start = time.perf_counter()
            raw_bytes = await image.read()
            try:
                img_bgr = decode_image_bytes(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            selected_spec = self._resolve_model(model_id, free_vs_pro_gate)
            height, width = img_bgr.shape[:2]
            lighting, color_tone, sharpness = _analyze_visual_aesthetics(img_bgr)
            detected: list[DetectedObject] = []

            if selected_spec is not None:
                yolo_hits = self._detector.detect_with_model(
                    model_id=selected_spec.model_id,
                    filename=selected_spec.filename,
                    image_bgr=img_bgr,
                    conf_threshold=conf_threshold,
                )
                detected = [
                    DetectedObject(
                        label_en=hit.label_en,
                        label_fa=hit.label_fa,
                        confidence=hit.confidence,
                        bbox_xywh=hit.bbox_xywh,
                    )
                    for hit in yolo_hits
                ]
                annotated_b64 = render_annotated_image_b64(img_bgr, yolo_hits)
                inference_mode = "onnx_multi_yolo"
                selected_id: str | None = selected_spec.model_id
            else:
                annotated_b64 = render_annotated_image_b64(img_bgr, [])
                inference_mode = "fallback_no_model"
                selected_id = None

            answer_fa = _build_persian_answer(
                question=question,
                width=width,
                height=height,
                lighting=lighting,
                objects=detected,
                selected_model=selected_id,
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

            return VisionQAOutput(
                pack_id=self.pack_id,
                question=question,
                answer_fa=answer_fa,
                image_width=width,
                image_height=height,
                lighting_status=lighting,
                color_tone_fa=color_tone,
                sharpness_status=sharpness,
                detected_objects=detected,
                annotated_image_b64=annotated_b64,
                inference_mode=inference_mode,
                selected_model_id=selected_id,
                elapsed_ms=elapsed_ms,
            )

        @router.post("/analyze-pro", response_model=ProVisionReport)
        async def analyze_pro_report(
            image: Annotated[UploadFile | None, File()] = None,
            question: Annotated[str, Form()] = "گزارش جامع تحلیلی تصویر",
            model_id: Annotated[str, Form()] = "auto",
        ) -> ProVisionReport:
            if not free_vs_pro_gate(self.pack_id, Edition.PRO):
                raise HTTPException(
                    status_code=403,
                    detail="این قابلیت مخصوص نسخه Pro است. لطفاً کد لایسنس خود را فعال کنید.",
                )

            start = time.perf_counter()
            if image is None:
                return ProVisionReport(
                    pack_id=self.pack_id,
                    edition="pro",
                    total_objects=0,
                    counts_by_label_fa={},
                    average_confidence=0.0,
                    lighting_status="نامشخص",
                    resolution="0x0",
                    selected_model_id=None,
                    executive_summary_fa=(
                        "نسخه Pro فعال است. برای دریافت گزارش کامل، تصویر ارسال کنید."
                    ),
                    report_text_fa=(
                        "گزارش وضعیت: لایسنس Pro پک Vision QA فعال و آماده بهره‌برداری است."
                    ),
                    elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
                )

            raw_bytes = await image.read()
            try:
                img_bgr = decode_image_bytes(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            selected_spec = self._resolve_model(model_id, free_vs_pro_gate)
            height, width = img_bgr.shape[:2]
            lighting, _, _ = _analyze_visual_aesthetics(img_bgr)

            detected: list[DetectedObject] = []
            selected_id: str | None = None
            if selected_spec is not None:
                selected_id = selected_spec.model_id
                hits = self._detector.detect_with_model(
                    model_id=selected_spec.model_id,
                    filename=selected_spec.filename,
                    image_bgr=img_bgr,
                    conf_threshold=0.30,
                )
                detected = [
                    DetectedObject(
                        label_en=h.label_en,
                        label_fa=h.label_fa,
                        confidence=h.confidence,
                        bbox_xywh=h.bbox_xywh,
                    )
                    for h in hits
                ]

            counts = dict(Counter(obj.label_fa for obj in detected))
            avg_conf = (
                round(sum(o.confidence for o in detected) / len(detected), 3)
                if detected
                else 0.0
            )
            counts_summary = (
                " | ".join(f"{k}: {v} عدد" for k, v in counts.items())
                if counts
                else "موردی یافت نشد"
            )
            exec_summary = (
                f"تحلیل تخصصی Pro ({width}x{height}، نور {lighting}): "
                f"مجموعاً {len(detected)} شیء شناسایی شد ({counts_summary})."
            )
            report_text = (
                f"=== گزارش تحلیلی PARSA AI Pro ===\n"
                f"پرسش: {question}\n"
                f"ابعاد تصویر: {width}x{height} پیکسل | وضعیت نور: {lighting}\n"
                f"مدل پردازشی: {selected_id or 'تحلیل پایه'}\n"
                f"تعداد کل اشیا: {len(detected)} | میانگین اطمینان: {int(avg_conf * 100)}%\n"
                f"تفکیک اقلام: {counts_summary}\n"
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

            return ProVisionReport(
                pack_id=self.pack_id,
                edition="pro",
                total_objects=len(detected),
                counts_by_label_fa=counts,
                average_confidence=avg_conf,
                lighting_status=lighting,
                resolution=f"{width}x{height}",
                selected_model_id=selected_id,
                executive_summary_fa=exec_summary,
                report_text_fa=report_text,
                elapsed_ms=elapsed_ms,
            )

        return router


def create_pack() -> PackInterface:
    """Factory function discovered dynamically by Core's PackLoader."""
    return VisionQAPack()
