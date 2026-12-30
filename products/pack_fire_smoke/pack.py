"""Specialized Fire & Smoke Detection pack with Physics, Multi-Cam ROI, Blackbox & Lab Sim."""

import time
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from parsa_core.config import settings
from parsa_core.hardware import detect_hardware
from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType
from parsa_core.pipeline import decode_image_bytes
from pydantic import BaseModel, Field

from products.pack_fire_smoke.alerts import (
    AlertDispatchConfig,
    AlertDispatchLog,
    SmartAlertDispatcher,
)
from products.pack_fire_smoke.blackbox import IncidentBlackboxManager, IncidentRecord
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
from products.pack_fire_smoke.simulator import LabScenario, generate_lab_frame_bgr
from products.pack_fire_smoke.zones import (
    DEFAULT_CAMERA_ID,
    CameraChannel,
    RoiZone,
    ZoneAndCameraManager,
    draw_zones_on_bgr,
    grab_camera_frame_bgr,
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
    """Structured Persian Fire & Smoke response with Physics, ROI, Blackbox & Spatial Alerts."""

    pack_id: str
    camera_id: str = DEFAULT_CAMERA_ID
    camera_name_fa: str = "دوربین اصلی"
    location_fa: str = "محوطه مرکزی"
    alert_level: Literal["safe", "warning", "critical"]
    alarm_triggered: bool
    latest_incident_id: str | None = None
    spatial_announcement_fa: str = ""
    consecutive_alert_frames: int = 1
    fire_count: int
    smoke_count: int
    ignored_zone_hits: int = 0
    critical_zones_triggered: list[str] = Field(default_factory=list)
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
    camera_label: str = "دوربین اصلی",
    critical_zones: list[str] | None = None,
) -> tuple[Literal["safe", "warning", "critical"], bool, int, int, str, str]:
    fire_items = [d for d in detections if d.label_en.lower() in {"fire", "flame"}]
    smoke_items = [d for d in detections if d.label_en.lower() == "smoke"]
    fire_count = len(fire_items)
    smoke_count = len(smoke_items)
    crit_note = (
        f" [ناحیه فوق‌حساس: {'، '.join(critical_zones)}]"
        if critical_zones
        else ""
    )

    if fire_count > 0:
        zones = "، ".join(dict.fromkeys(d.zone_fa for d in fire_items))
        max_conf = int(max(d.confidence for d in fire_items) * 100)
        confirmed = consecutive_frames >= required_frames
        if fire_stage == "flashover_risk" and confirmed:
            title = f"هشدار فوق‌بحرانی در {camera_label}: حریق در حال گسترش!"
        elif confirmed:
            title = f"هشدار بحرانی در {camera_label}: آتش‌سوزی شناسایی شد!"
        else:
            title = f"در حال تأیید فیزیکی شعله ({consecutive_frames}/{required_frames})..."

        growth_note = f" (نرخ رشد {growth_rate}% در ثانیه)" if growth_rate > 5.0 else ""
        advice = (
            f"هشدار! {fire_count} کانون شعله در {camera_label} ({zones}) با اطمینان "
            f"{max_conf}%{growth_note}{crit_note} شناسایی شد. فوراً محل را ایمن‌سازی کنید."
        )
        return "critical", confirmed, fire_count, smoke_count, title, advice

    if smoke_count > 0:
        zones = "، ".join(dict.fromkeys(d.zone_fa for d in smoke_items))
        max_conf = int(max(d.confidence for d in smoke_items) * 100)
        confirmed = consecutive_frames >= required_frames
        title = (
            f"هشدار اولیه در {camera_label}: دود مشاهده شد!"
            if confirmed
            else f"در حال تأیید حرکت دود ({consecutive_frames}/{required_frames})..."
        )
        advice = (
            f"توجه! {smoke_count} توده دود در {camera_label} ({zones}) با اطمینان "
            f"{max_conf}%{crit_note} مشاهده شد. احتمال شروع حریق وجود دارد."
        )
        return "warning", confirmed, 0, smoke_count, title, advice

    return (
        "safe",
        False,
        0,
        0,
        f"وضعیت ایمن ({camera_label}): آتش یا دودی مشاهده نشد",
        f"محیط تحت پوشش {camera_label} عادی و ایمن است و هیچ نشانه شعله یا دودی ثبت نشد.",
    )


class FireSmokePack(PackInterface):
    """Specialized capability pack exclusively for Fire & Smoke Early Detection."""

    pack_id = "pack_fire_smoke"
    name = "سامانه تشخیص هوشمند آتش‌سوزی و دود"
    version = "1.4.0"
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
        self._zones = ZoneAndCameraManager(
            storage_path=pack_models_dir / "cameras_config.json",
        )
        incidents_db = Path(settings.db_path).with_name("fire_incidents.db")
        self._blackbox = IncidentBlackboxManager(
            db_path=incidents_db,
            artifacts_dir=pack_models_dir / "blackbox",
        )
        self._alerts = SmartAlertDispatcher(
            config_path=pack_models_dir / "alerts_config.json",
        )
        self._physics_by_cam: dict[str, FirePhysicsAnalyzer] = {}
        self._hits_by_cam: dict[str, int] = {}
        self._sim_step: int = 0
        self._spec_map: dict[str, ModelSpec] = {
            spec.model_id: spec for spec in self.model_requirements
        }

    def _get_physics(self, camera_id: str) -> FirePhysicsAnalyzer:
        if camera_id not in self._physics_by_cam:
            self._physics_by_cam[camera_id] = FirePhysicsAnalyzer(history_size=8)
        return self._physics_by_cam[camera_id]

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
                    detail=(
                        f"مدل موردنظر '{spec.filename}' در مسیر models/pack_fire_smoke یافت نشد."
                    ),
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

    def _process_bgr_frame(
        self,
        img_bgr: np.ndarray,
        camera_id: str,
        model_id: str,
        conf_threshold: float,
        include_annotated: bool,
        free_vs_pro_gate: EditionGateFn,
        required_frames: int,
        is_stream: bool,
    ) -> FireDetectionOutput:
        start = time.perf_counter()
        selected_spec = self._resolve_model(model_id, free_vs_pro_gate)
        cam = self._zones.get_camera(camera_id)
        height, width = img_bgr.shape[:2]

        proc_bgr, low_light_boosted = enhance_low_light_bgr(img_bgr)
        raw_hits, inf_mode = self._detector.detect(
            image_bgr=proc_bgr,
            model_id=selected_spec.model_id if selected_spec else None,
            filename=selected_spec.filename if selected_spec else None,
            conf_threshold=conf_threshold,
        )

        zone_hits, ignored_hits, crit_zones = self._zones.filter_detections_by_zones(
            camera_id=camera_id,
            detections=raw_hits,
            img_w=width,
            img_h=height,
        )

        physics = self._get_physics(camera_id)
        filtered_hits, telemetry = physics.evaluate(
            image_bgr=proc_bgr,
            detections=zone_hits,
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
            prev_streak = self._hits_by_cam.get(camera_id, 0)
            streak = (prev_streak + 1) if items else 0
            self._hits_by_cam[camera_id] = streak
        else:
            streak = 1 if items else 0

        cam_label = f"{cam.name_fa} ({cam.location_fa})"
        alert_level, alarm_triggered, fire_cnt, smoke_cnt, title_fa, advice_fa = (
            _evaluate_fire_status(
                detections=items,
                consecutive_frames=streak,
                required_frames=required_frames,
                fire_stage=telemetry.fire_stage,
                growth_rate=telemetry.growth_rate_pct_per_sec,
                camera_label=cam_label,
                critical_zones=crit_zones,
            )
        )

        summary = telemetry.physics_summary_fa
        if ignored_hits > 0:
            summary = f"{summary} • {ignored_hits} مورد در ناحیه مجاز نادیده گرفته شد"

        self._blackbox.push_frame(camera_id, proc_bgr)

        latest_inc_id: str | None = None
        spatial_voice = ""
        if alarm_triggered:
            with_zones = draw_zones_on_bgr(proc_bgr, cam.zones)
            max_conf = max((d.confidence for d in items), default=0.0)
            recorded = self._blackbox.record_if_triggered(
                camera_id=cam.camera_id,
                camera_name_fa=cam.name_fa,
                location_fa=cam.location_fa,
                alert_level=alert_level,
                fire_stage=telemetry.fire_stage,
                fire_count=fire_cnt,
                smoke_count=smoke_cnt,
                max_confidence=max_conf,
                growth_rate=telemetry.growth_rate_pct_per_sec,
                critical_zones=crit_zones,
                status_title_fa=title_fa,
                advice_fa=advice_fa,
                annotated_bgr=with_zones,
            )
            if recorded is not None:
                latest_inc_id = recorded.incident_id
            spatial_voice = self._alerts.dispatch_if_needed(
                alert_level=alert_level,
                camera_name_fa=cam.name_fa,
                location_fa=cam.location_fa,
                status_title_fa=title_fa,
                incident_id=latest_inc_id,
            )

        annotated_b64: str | None = None
        if include_annotated:
            with_zones = draw_zones_on_bgr(proc_bgr, cam.zones)
            annotated_b64 = render_fire_alert_image_b64(with_zones, filtered_hits, alert_level)

        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        return FireDetectionOutput(
            pack_id=self.pack_id,
            camera_id=cam.camera_id,
            camera_name_fa=cam.name_fa,
            location_fa=cam.location_fa,
            alert_level=alert_level,
            alarm_triggered=alarm_triggered,
            latest_incident_id=latest_inc_id,
            spatial_announcement_fa=spatial_voice,
            consecutive_alert_frames=streak,
            fire_count=fire_cnt,
            smoke_count=smoke_cnt,
            ignored_zone_hits=ignored_hits,
            critical_zones_triggered=crit_zones,
            fire_stage=telemetry.fire_stage,
            flicker_score=telemetry.flicker_score,
            upward_drift_score=telemetry.upward_drift_score,
            growth_rate_pct_per_sec=telemetry.growth_rate_pct_per_sec,
            low_light_enhanced=telemetry.low_light_enhanced,
            false_alarm_filtered_count=telemetry.false_alarm_filtered_count,
            physics_summary_fa=summary,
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

        @router.get("/alerts/config")
        async def get_alerts_config() -> dict[str, object]:
            """Expose alert configuration status without returning credentials or endpoints."""
            cfg = self._alerts.get_config()
            return {
                "webhook_configured": bool(cfg.webhook_url.strip()),
                "telegram_configured": bool(
                    cfg.telegram_bot_token.strip() and cfg.telegram_chat_id.strip()
                ),
                "iot_relay_configured": bool(cfg.iot_relay_url.strip()),
                "enable_spatial_voice": cfg.enable_spatial_voice,
                "min_alert_level": cfg.min_alert_level,
            }

        @router.put("/alerts/config", response_model=AlertDispatchConfig)
        async def update_alerts_config(cfg: AlertDispatchConfig) -> AlertDispatchConfig:
            return self._alerts.update_config(cfg)

        @router.get("/alerts/logs", response_model=list[AlertDispatchLog])
        async def get_alerts_logs() -> list[AlertDispatchLog]:
            return self._alerts.list_logs()

        @router.post("/alerts/test", response_model=AlertDispatchLog)
        async def trigger_test_alert() -> AlertDispatchLog:
            return self._alerts.send_test_signal()

        @router.post("/simulate/{scenario}", response_model=FireDetectionOutput)
        async def simulate_fire_lab_scenario(
            scenario: LabScenario,
            camera_id: Annotated[str, Form()] = DEFAULT_CAMERA_ID,
            is_stream: Annotated[bool, Form()] = False,
        ) -> FireDetectionOutput:
            """Run a high-realism synthetic laboratory fire/smoke/trap test scenario."""
            self._sim_step += 1
            frame_bgr = generate_lab_frame_bgr(scenario, step=self._sim_step)
            return self._process_bgr_frame(
                img_bgr=frame_bgr,
                camera_id=camera_id,
                model_id="auto",
                conf_threshold=0.35,
                include_annotated=True,
                free_vs_pro_gate=free_vs_pro_gate,
                required_frames=1,
                is_stream=is_stream,
            )

        @router.get("/cameras", response_model=list[CameraChannel])
        async def list_cameras() -> list[CameraChannel]:
            return self._zones.list_cameras()

        @router.post("/cameras", response_model=CameraChannel)
        async def register_or_update_camera(camera: CameraChannel) -> CameraChannel:
            return self._zones.upsert_camera(camera)

        @router.delete("/cameras/{camera_id}")
        async def remove_camera(camera_id: str) -> dict[str, str]:
            if not self._zones.delete_camera(camera_id):
                raise HTTPException(
                    status_code=400,
                    detail="دوربین اصلی قابل حذف نیست یا دوربین موردنظر یافت نشد.",
                )
            self._physics_by_cam.pop(camera_id, None)
            self._hits_by_cam.pop(camera_id, None)
            return {"status": "deleted", "camera_id": camera_id}

        @router.put("/cameras/{camera_id}/zones", response_model=CameraChannel)
        async def update_camera_zones(
            camera_id: str,
            zones: list[RoiZone],
        ) -> CameraChannel:
            return self._zones.set_camera_zones(camera_id, zones)

        @router.get("/incidents", response_model=list[IncidentRecord])
        async def list_blackbox_incidents(limit: int = 50) -> list[IncidentRecord]:
            return self._blackbox.list_incidents(limit=limit)

        @router.post("/incidents/{incident_id}/ack")
        async def acknowledge_blackbox_incident(incident_id: str) -> dict[str, str]:
            if not self._blackbox.acknowledge_incident(incident_id):
                raise HTTPException(status_code=404, detail="حادثه موردنظر یافت نشد.")
            return {"status": "acknowledged", "incident_id": incident_id}

        @router.delete("/incidents/{incident_id}")
        async def delete_blackbox_incident(incident_id: str) -> dict[str, str]:
            if not self._blackbox.delete_incident(incident_id):
                raise HTTPException(status_code=404, detail="حادثه موردنظر یافت نشد.")
            return {"status": "deleted", "incident_id": incident_id}

        @router.get("/incidents/{incident_id}/snapshot")
        async def get_incident_snapshot(incident_id: str) -> FileResponse:
            path = self._blackbox.get_artifact_path(incident_id, "snapshot")
            if path is None:
                raise HTTPException(status_code=404, detail="تصویر مستند حادثه یافت نشد.")
            return FileResponse(path=str(path), media_type="image/jpeg", filename=path.name)

        @router.get("/incidents/{incident_id}/clip")
        async def get_incident_clip(incident_id: str) -> FileResponse:
            path = self._blackbox.get_artifact_path(incident_id, "clip")
            if path is None:
                raise HTTPException(status_code=404, detail="ویدیوی جعبه‌سیاه حادثه یافت نشد.")
            return FileResponse(
                path=str(path),
                media_type="video/x-msvideo",
                filename=path.name,
            )

        @router.get("/reports/excel-csv")
        async def download_excel_csv_report() -> Response:
            csv_bytes = self._blackbox.export_csv_bytes()
            return Response(
                content=csv_bytes,
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": 'attachment; filename="parsa-fire-incidents.csv"',
                },
            )

        @router.get("/reports/official-html", response_class=HTMLResponse)
        async def view_official_printable_report(
            incident_id: Annotated[str | None, Query()] = None,
        ) -> HTMLResponse:
            html_doc = self._blackbox.render_official_html_report(incident_id=incident_id)
            return HTMLResponse(content=html_doc)

        @router.post("/cameras/{camera_id}/poll", response_model=FireDetectionOutput)
        async def poll_registered_camera(
            camera_id: str,
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
            confirm_frames: Annotated[int, Form()] = 2,
            include_annotated: Annotated[bool, Form()] = True,
        ) -> FireDetectionOutput:
            """Capture a frame directly from a registered RTSP/IP/local camera and analyze it."""
            cam = self._zones.get_camera(camera_id)
            if not cam.stream_url.strip():
                raise HTTPException(
                    status_code=400,
                    detail=f"برای دوربین '{cam.name_fa}' آدرس RTSP یا HTTP ثبت نشده است.",
                )
            try:
                frame_bgr = grab_camera_frame_bgr(cam.stream_url)
            except ValueError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc

            return self._process_bgr_frame(
                img_bgr=frame_bgr,
                camera_id=camera_id,
                model_id=model_id,
                conf_threshold=conf_threshold,
                include_annotated=include_annotated,
                free_vs_pro_gate=free_vs_pro_gate,
                required_frames=max(1, min(10, confirm_frames)),
                is_stream=True,
            )

        @router.post("/detect", response_model=FireDetectionOutput)
        async def detect_fire_in_image(
            image: Annotated[UploadFile, File()],
            camera_id: Annotated[str, Form()] = DEFAULT_CAMERA_ID,
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
            include_annotated: Annotated[bool, Form()] = True,
        ) -> FireDetectionOutput:
            raw_bytes = await image.read()
            try:
                img_bgr = decode_image_bytes(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            return self._process_bgr_frame(
                img_bgr=img_bgr,
                camera_id=camera_id,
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
            camera_id: Annotated[str, Form()] = DEFAULT_CAMERA_ID,
            model_id: Annotated[str, Form()] = "auto",
            conf_threshold: Annotated[float, Form()] = 0.35,
            confirm_frames: Annotated[int, Form()] = 2,
        ) -> FireDetectionOutput:
            """Stateful live camera endpoint with physics, ROI zones & blackbox recording."""
            raw_bytes = await image.read()
            try:
                img_bgr = decode_image_bytes(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            return self._process_bgr_frame(
                img_bgr=img_bgr,
                camera_id=camera_id,
                model_id=model_id,
                conf_threshold=conf_threshold,
                include_annotated=False,
                free_vs_pro_gate=free_vs_pro_gate,
                required_frames=max(1, min(10, confirm_frames)),
                is_stream=True,
            )

        @router.post("/reset-monitor")
        async def reset_live_monitor(
            camera_id: Annotated[str, Form()] = DEFAULT_CAMERA_ID,
        ) -> dict[str, str]:
            self._hits_by_cam[camera_id] = 0
            if camera_id in self._physics_by_cam:
                self._physics_by_cam[camera_id].reset()
            return {"status": "reset", "camera_id": camera_id}

        return router


def create_pack() -> PackInterface:
    """Factory function discovered dynamically by Core's PackLoader."""
    return FireSmokePack()
