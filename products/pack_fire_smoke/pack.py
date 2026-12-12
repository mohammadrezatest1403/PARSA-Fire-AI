"""Specialized Fire & Smoke Detection capability pack with Spatio-Temporal Physics."""

import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from parsa_core.config import settings
from parsa_core.hardware import detect_hardware
from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType
from parsa_core.pipeline import decode_image_bytes
from products.pack_fire_smoke.detector import (
    FireSmokeDetector,
    describe_fire_zone_fa,
    render_fire_alert_image_b64,
)
from products.pack_fire_smoke.physics import (
    FirePhysicsAnalyzer,
    FireStage,
    enhance_low_light_bgr,
)


class FireDetectionItem(BaseModel):
    """Single detected fire or smoke region."""

    label_en: str
    label_fa: str
    confidence: float
    bbox_xywh: list[int] = Field(default_factory=list)
    zone_fa: str = "در کادر"


class FireModelOption(BaseModel):
    """Describes a registered YOLO fire/smoke model option."""

    model_id: str
    filename: str
    tier: str
    description_fa: str
    installed: bool


class FireDetectionInput(BaseModel):
    """Input schema for fire & smoke detection."""

    conf_threshold: float = 0.35
    model_id: str = "auto"


class FireDetectionOutput(BaseModel):
    """Structured Persian Fire & Smoke Detection response with physics telemetry."""

    pack_id: str
    alert_level: Literal["safe", "warning", "critical"]
    alarm_triggered: bool
    consecutive_alert_frames: int = 1
    fire_count: int
    smoke_count: int
    fire_stage: FireStage = "none"
    flicker_score: float = 0.0
    upward_drift_score: float = 0.0
    growth_rate_pct_per_sec: float = 0.0
    low_light_enhanced: bool = False
    false_alarm_filtered_count: int = 0
    physics_summary_fa: str = "بدون حریق"
    status_title_fa: str
    advice_fa: str
    image_width: int
    image_height: int
    detections: list[FireDetectionItem]
    annotated_image_b64: str | None = None
    inference_mode: str
    selected_model_id: str | None = None
    elapsed_ms: float


def _evaluate_fire_status(
    detections: list[FireDetectionItem],
    consecutive_frames: int,
    required_frames: int = 1,
    fire_stage: FireStage = "none",
    growth_rate: float = 0.0,
) -> tuple[Literal["safe", "warning", "critical"], bool, int, int, str, str]:
    fire_items = [d for d in detections if d.label_en.lower() in {"fire", "flame"}]
    smoke_items = [d for d in detections if d.label_en.lower() == "smoke"]
    fire_count = len(fire_items)
    smoke_count = len(smoke_items)

    if fire_count > 0:
        zones = "، ".join(dict.fromkeys(d.zone_fa for d in fire_items))
        max_conf = int(max(d.confidence for d in fire_items) * 100)
        confirmed = consecutive_frames >= required_frames
        if fire_stage == "flashover_risk" and confirmed:
            title = "هشدار فوق‌بحرانی: حریق در حال گسترش سریع!"
        elif confirmed:
            title = "هشدار بحرانی: آتش‌سوزی شناسایی شد!"
        else:
            title = f"در حال تأیید فیزیکی شعله ({consecutive_frames}/{required_frames})..."

        growth_note = (
            f" (نرخ رشد {growth_rate}% در ثانیه)" if growth_rate > 5.0 else ""
        )
        advice = (
            f"هشدار! {fire_count} کانون شعله آتش در {zones} با اطمینان {max_conf}%{growth_note} "
            "شناسایی شد. فوراً محل را بررسی و ایمن‌سازی کنید."
        )
        return "critical", confirmed, fire_count, smoke_count, title, advice

    if smoke_count > 0:
        zones = "، ".join(dict.fromkeys(d.zone_fa for d in smoke_items))
        max_conf = int(max(d.confidence for d in smoke_items) * 100)
        confirmed = consecutive_frames >= required_frames
        title = (
            "هشدار اولیه: دود در محیط مشاهده شد!"
            if confirmed
            else f"در حال تأیید حرکت دود ({consecutive_frames}/{required_frames})..."
        )
        advice = (
            f"توجه! {smoke_count} توده دود در {zones} با اطمینان {max_conf}% مشاهده شد. "
            "احتمال شروع حریق وجود دارد."
        )
        return "warning", confirmed, 0, smoke_count, title, advice

    return (
        "safe",
        False,
        0,
        0,
        "وضعیت ایمن: آتش یا دودی مشاهده نشد",
        "محیط در این تصویر عادی و ایمن است و هیچ نشانه شعله یا دودی ثبت نشد.",
    )


class FireSmokePack(PackInterface):
    """Specialized capability pack exclusively for Fire & Smoke Early Detection."""

    pack_id = "pack_fire_smoke"
    name = "سامانه تشخیص هوشمند آتش‌سوزی و دود"
    version = "1.1.0"
    task_type = TaskType.QA
    supported_editions = [Edition.FREE, Edition.PRO]
    input_schema = FireDetectionInput
    output_schema = FireDetectionOutput
    model_requirements = [
        ModelSpec(
            model_id="fire-smoke-n",
            filename="fire_smoke_n.onnx",
            pack_id="pack_fire_smoke",
            version="1.0.0",
            task_family="fire_detection",
            tier="free",
            description_fa="مدل سریع تشخیص آتش و دود (Nano — نسخه رایگان)",
        ),
        ModelSpec(
            model_id="fire-smoke-s",
            filename="fire_smoke_s.onnx",
            pack_id="pack_fire_smoke",
            version="1.0.0",
            task_family="fire_detection",
            tier="pro",
            description_fa="مدل دقیق صنعتی تشخیص آتش و دود (Small — نسخه Pro)",
        ),
    ]

    def __init__(self) -> None:
        pack_models_dir = Path(settings.models_dir) / self.pack_id
        prefer_gpu = detect_hardware().recommended_device == "cuda"
        self._detector = FireSmokeDetector(
            models_dir=pack_models_dir,
            prefer_gpu=prefer_gpu,
        )
        self._physics = FirePhysicsAnalyzer(history_size=8)
        self._spec_map: dict[str, ModelSpec] = {
            spec.model_id: spec for spec in self.model_requirements
        }
        self._consecutive_hits: int = 0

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
                    detail=f"مدل '{requested_model_id}' در پک آتش‌سوزی ثبت نشده است.",
                )
            if spec.tier == "pro" and not free_vs_pro_gate(self.pack_id, Edition.PRO):
                raise HTTPException(
                    status_code=403,
                    detail="استفاده از مدل صنعتی دقیق آتش‌سوزی نیازمند لایسنس Pro است.",
                )
            if not self._detector.is_model_available(spec.filename):
                raise HTTPException(
                    status_code=404,
                    detail=f"فایل مدل '{spec.filename}' در پوشه models/pack_fire_smoke نصب نشده است.",
                )
            return spec

        has_pro = free_vs_pro_gate(self.pack_id, Edition.PRO)
        for mid in ("fire-smoke-s", "fire-smoke-n"):
            spec = self._spec_map[mid]
            if spec.tier == "pro" and not has_pro:
                continue
            if self._detector.is_model_available(spec.filename):
                return spec
        return None

    def _run_detection(
        self,
        raw_bytes: bytes,
        model_id: str,
        conf_threshold: float,
        include_annotated: bool,
        free_vs_pro_gate: EditionGateFn,
        required_frames: int,
        is_stream: bool,
    ) -> FireDetectionOutput:
        start = time.perf_counter()
        try:
            img_bgr = decode_image_bytes(raw_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        selected_spec = self._resolve_model(model_id, free_vs_pro_gate)
        height, width = img_bgr.shape[:2]

        proc_bgr, low_light_boosted = enhance_low_light_bgr(img_bgr)
        raw_hits, inf_mode = self._detector.detect(
            image_bgr=proc_bgr,
            model_id=selected_spec.model_id if selected_spec else None,
            filename=selected_spec.filename if selected_spec else None,
            conf_threshold=conf_threshold,
        )

        filtered_hits, telemetry = self._physics.evaluate(
            image_bgr=proc_bgr,
            detections=raw_hits,
            low_light_enhanced=low_light_boosted,
            is_stream=is_stream,
        )

        items = [
            FireDetectionItem(
                label_en=h.label_en,
                label_fa=h.label_fa,
                confidence=h.confidence,
                bbox_xywh=h.bbox_xywh,
                zone_fa=describe_fire_zone_fa(h.bbox_xywh, width, height),
            )
            for h in filtered_hits
        ]

        if required_frames > 1:
            if items:
                self._consecutive_hits += 1
            else:
                self._consecutive_hits = 0
            streak = self._consecutive_hits
        else:
            streak = 1 if items else 0

        alert_level, alarm_triggered, fire_cnt, smoke_cnt, title_fa, advice_fa = (
            _evaluate_fire_status(
                detections=items,
                consecutive_frames=streak,
                required_frames=required_frames,
                fire_stage=telemetry.fire_stage,
                growth_rate=telemetry.growth_rate_pct_per_sec,
            )
        )

        annotated_b64 = (
            render_fire_alert_image_b64(proc_bgr, filtered_hits, alert_level)
            if include_annotated
            else None
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        return FireDetectionOutput(
            pack_id=self.pack_id,
            alert_level=alert_level,
            alarm_triggered=alarm_triggered,
            consecutive_alert_frames=streak,
            fire_count=fire_cnt,
            smoke_count=smoke_cnt,
            fire_stage=telemetry.fire_stage,
            flicker_score=telemetry.flicker_score,
            upward_drift_score=telemetry.upward_drift_score,
            growth_rate_pct_per_sec=telemetry.growth_rate_pct_per_sec,
            low_light_enhanced=telemetry.low_light_enhanced,
            false_alarm_filtered_count=telemetry.false_alarm_filtered_count,
            physics_summary_fa=telemetry.physics_summary_fa,
            status_title_fa=title_fa,
            advice_fa=advice_fa,
            image_width=width,
            image_height=height,
            detections=items,
            annotated_image_b64=annotated_b64,
            inference_mode=inf_mode,
            selected_model_id=selected_spec.model_id if selected_spec else "builtin-fire-sensor",
            elapsed_ms=elapsed_ms,
        )

    def create_router(self, free_vs_pro_gate: EditionGateFn) -> APIRouter:
        router = APIRouter()

        @router.get("/models", response_model=list[FireModelOption])
        async def list_fire_models() -> list[FireModelOption]:
            return [
                FireModelOption(
                    model_id=spec.model_id,
                    filename=spec.filename,
                    tier=spec.tier,
                    description_fa=spec.description_fa,
                    installed=self._detector.is_model_available(spec.filename),
                )
                for spec in self.model_requirements
            ]

        @router.post("/detect", response_model=FireDetectionOutput)
        async def detect_fire_in_image(
            image: Annotated[UploadFile, File()],
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
            include_annotated: Annotated[bool, Form()] = True,
        ) -> FireDetectionOutput:
            raw_bytes = await image.read()
            return self._run_detection(
                raw_bytes=raw_bytes,
                model_id=model_id,
                conf_threshold=conf_threshold,
                include_annotated=include_annotated,
                free_vs_pro_gate=free_vs_pro_gate,
                required_frames=1,
                is_stream=False,
            )

        @router.post("/detect-stream-frame", response_model=FireDetectionOutput)
        async def detect_fire_in_live_frame(
            image: Annotated[UploadFile, File()],
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
            confirm_frames: Annotated[int, Form()] = 2,
        ) -> FireDetectionOutput:
            """Stateful live camera endpoint with temporal physics & false-alarm filtering."""
            raw_bytes = await image.read()
            return self._run_detection(
                raw_bytes=raw_bytes,
                model_id=model_id,
                conf_threshold=conf_threshold,
                include_annotated=False,
                free_vs_pro_gate=free_vs_pro_gate,
                required_frames=max(1, min(10, confirm_frames)),
                is_stream=True,
            )

        @router.post("/reset-monitor")
        async def reset_live_monitor() -> dict[str, str]:
            self._consecutive_hits = 0
            self._physics.reset()
            return {"status": "reset"}

        return router


def create_pack() -> PackInterface:
    """Factory function discovered dynamically by Core's PackLoader."""
    return FireSmokePack()
