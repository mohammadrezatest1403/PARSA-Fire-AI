from pathlib import Path

FILES: dict[str, str] = {
    "core/parsa_core/assistant/engine.py": '''"""Lightweight domain-specialized conversational Vision Assistant for PARSA AI."""

import importlib.util
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class SceneObjectSummary(BaseModel):
    """Detected object metadata passed into the conversational vision assistant."""

    label_en: str = ""
    label_fa: str
    confidence: float
    bbox_xywh: list[int] = Field(default_factory=list)


class SceneContext(BaseModel):
    """Visual scene state captured from the latest image or live camera frame."""

    image_width: int = 0
    image_height: int = 0
    lighting_status: str = "نامشخص"
    selected_model_id: str | None = None
    detected_objects: list[SceneObjectSummary] = Field(default_factory=list)
    last_answer_fa: str = ""


class AssistantMessage(BaseModel):
    """Single turn in the user-assistant conversation history."""

    role: Literal["user", "assistant"]
    content: str


class AssistantChatRequest(BaseModel):
    """Chat request payload for PARSA specialized Vision Assistant."""

    message: str = Field(..., min_length=1, max_length=2000)
    history: list[AssistantMessage] = Field(default_factory=list)
    scene: SceneContext | None = None


class AssistantChatResponse(BaseModel):
    """Structured Persian response with suggested follow-up prompts."""

    reply_fa: str
    engine_mode: str
    suggestions_fa: list[str]
    elapsed_ms: float


def _describe_position_fa(
    bbox_xywh: list[int],
    img_w: int,
    img_h: int,
) -> str:
    """Convert [x, y, w, h] coordinates into natural Persian spatial description."""
    if len(bbox_xywh) != 4 or img_w <= 0 or img_h <= 0:
        return "نامشخص"
    x, y, w, h = bbox_xywh
    cx = (x + w / 2.0) / img_w
    cy = (y + h / 2.0) / img_h

    horiz = "سمت چپ" if cx < 0.36 else ("سمت راست" if cx > 0.64 else "بخش میانی")
    vert = "بالای" if cy < 0.36 else ("پایین" if cy > 0.64 else "مرکز")
    return f"{vert} و {horiz} تصویر"


def _count_by_label(objects: list[SceneObjectSummary]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for obj in objects:
        counts[obj.label_fa] = counts.get(obj.label_fa, 0) + 1
    return counts


class ParsaVisionAssistant:
    """Hybrid lightweight AI assistant specialized in visual scene Q&A and PARSA AI workflows."""

    def __init__(self, models_dir: str | Path = "models") -> None:
        self.models_dir = Path(models_dir)
        self.gguf_model_path = self.models_dir / "core" / "parsa_assistant.gguf"

    @property
    def has_local_gguf(self) -> bool:
        return (
            importlib.util.find_spec("llama_cpp") is not None
            and self.gguf_model_path.is_file()
        )

    def _build_suggestions(self, scene: SceneContext | None) -> list[str]:
        if scene is None or not scene.detected_objects:
            return [
                "چطور تصویر یا دوربین زنده را تحلیل کنم؟",
                "چه مدل‌های YOLO در این نرم‌افزار فعال هستند؟",
                "تفاوت نسخه رایگان و نسخه Pro چیست؟",
            ]
        first_label = scene.detected_objects[0].label_fa
        return [
            "تعداد دقیق هر شیء در تصویر چقدر است؟",
            f"«{first_label}» دقیقاً در کجای تصویر قرار دارد؟",
            "کدام شیء از همه بزرگ‌تر یا نزدیک‌تر است؟",
        ]

    def _reason_over_scene(
        self,
        message: str,
        history: list[AssistantMessage],
        scene: SceneContext | None,
    ) -> str:
        q = message.strip()
        q_lower = q.lower()

        # Product & usage guidance questions
        if any(k in q for k in ("لایسنس", "pro", "پرو", "خرید", "ارتقا")) or "pro" in q_lower:
            return (
                "برای فعال‌سازی نسخه حرفه‌ای (Pro)، کد لایسنس خود را در بخش "
                "«فعال‌سازی لایسنس» وارد کنید. با فعال شدن نسخه Pro، مدل‌های دقیق‌تر "
                "YOLOv8s و YOLO11s و همچنین گزارش تحلیلی جامع با خروجی قابل دانلود باز می‌شوند."
            )

        if any(k in q for k in ("دوربین", "زنده", "live", "موبایل", "گوشی")):
            return (
                "می‌توانید از تب «پایش زنده دوربین (Live)» برای تشخیص لحظه‌ای روی وب‌کم یا "
                "دوربین گوشی استفاده کنید، یا با اسکن کد QR نمایش‌داده‌شده در داشبورد، "
                "برنامه را مستقیم روی گوشی آیفون یا اندروید باز کنید."
            )

        if scene is None or (scene.image_width == 0 and not scene.detected_objects):
            return (
                "من دستیار تخصصی بینایی PARSA AI هستم. هنوز تصویری تحلیل نشده است؛ "
                "یک عکس انتخاب کنید یا «پایش زنده دوربین» را روشن کنید تا درباره اشیا، "
                "تعداد، موقعیت مکانی و وضعیت صحنه با هم گفت‌وگو کنیم."
            )

        objects = scene.detected_objects
        counts = _count_by_label(objects)

        # 1. Counting queries
        if any(k in q for k in ("چند", "تعداد", "شمارش", "چنتا")):
            if not objects:
                return (
                    "در تصویر فعلی هیچ شیء مشخصی توسط مدل YOLO شناسایی نشده است. "
                    "می‌توانید نور محیط را بهتر کنید یا از مدل دقیق‌تر استفاده نمایید."
                )
            matched_labels = [lbl for lbl in counts if lbl in q]
            if matched_labels:
                details = " و ".join(
                    f"{counts[lbl]} عدد «{lbl}»" for lbl in matched_labels
                )
                return f"بر اساس تحلیل انجام‌شده، در این صحنه {details} مشاهده می‌شود."
            summary = "، ".join(f"{lbl}: {cnt} عدد" for lbl, cnt in counts.items())
            return (
                f"در مجموع {len(objects)} شیء در تصویر شناسایی شده است "
                f"که به این صورت تفکیک می‌شوند: {summary}."
            )

        # 2. Spatial / location queries
        if any(k in q for k in ("کجا", "موقعیت", "سمت", "چپ", "راست", "بالا", "پایین", "مکان")):
            if not objects:
                return "شیئی در تصویر فعلی شناسایی نشده که موقعیت مکانی آن را بررسی کنم."
            target_objs = [o for o in objects if o.label_fa in q] or objects[:4]
            lines = [
                f"• {obj.label_fa} (اطمینان {int(obj.confidence * 100)}%): "
                f"در {_describe_position_fa(obj.bbox_xywh, scene.image_width, scene.image_height)}"
                for obj in target_objs
            ]
            return "موقعیت مکانی اشیای شناسایی‌شده در کادر تصویر:\n" + "\n".join(lines)

        # 3. Size / proximity queries
        if any(k in q for k in ("نزدیک", "دور", "بزرگ", "کوچک", "مهم")):
            valid = [o for o in objects if len(o.bbox_xywh) == 4]
            if not valid:
                return "اطلاعات ابعاد کادر اشیا در تصویر فعلی موجود نیست."
            largest = max(valid, key=lambda o: o.bbox_xywh[2] * o.bbox_xywh[3])
            pos = _describe_position_fa(
                largest.bbox_xywh, scene.image_width, scene.image_height
            )
            return (
                f"نزدیک‌ترین و بزرگ‌ترین شیء در صحنه «{largest.label_fa}» "
                f"(با اطمینان {int(largest.confidence * 100)}%) است که در {pos} قرار دارد."
            )

        # 4. General scene summary / follow-up explanation
        if not objects:
            return (
                f"تصویر با ابعاد {scene.image_width}×{scene.image_height} پیکسل و "
                f"وضعیت نور «{scene.lighting_status}» بررسی شد، اما شیئی از کلاس‌های مدل "
                f"({scene.selected_model_id or 'تحلیل پایه'}) در آن یافت نشد."
            )

        parts: list[str] = []
        for idx, obj in enumerate(objects[:5], start=1):
            pos = _describe_position_fa(obj.bbox_xywh, scene.image_width, scene.image_height)
            parts.append(
                f"{idx}) {obj.label_fa} با اطمینان {int(obj.confidence * 100)}% در {pos}"
            )
        intro = (
            "تحلیل تکمیلی صحنه بر اساس داده‌های بینایی:"
            if history
            else "خلاصه هوشمند صحنه فعلی:"
        )
        return (
            f"{intro}\n"
            f"• ابعاد و نور: {scene.image_width}×{scene.image_height} پیکسل ({scene.lighting_status})\n"
            f"• مدل فعال: {scene.selected_model_id or 'خودکار'}\n"
            f"• جزئیات اشیا:\n" + "\n".join(parts)
        )

    def chat(self, request: AssistantChatRequest) -> AssistantChatResponse:
        """Respond in Persian using scene context and conversation history."""
        start = time.perf_counter()
        reply = self._reason_over_scene(
            message=request.message,
            history=request.history,
            scene=request.scene,
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return AssistantChatResponse(
            reply_fa=reply,
            engine_mode="parsa_vision_reasoner_v1",
            suggestions_fa=self._build_suggestions(request.scene),
            elapsed_ms=elapsed_ms,
        )
''',
    "core/parsa_core/assistant/__init__.py": '''"""Specialized lightweight conversational Vision Assistant package."""

from parsa_core.assistant.engine import (
    AssistantChatRequest,
    AssistantChatResponse,
    AssistantMessage,
    ParsaVisionAssistant,
    SceneContext,
    SceneObjectSummary,
)

__all__ = [
    "AssistantChatRequest",
    "AssistantChatResponse",
    "AssistantMessage",
    "ParsaVisionAssistant",
    "SceneContext",
    "SceneObjectSummary",
]
''',
    "core/parsa_core/app.py": '''"""FastAPI application factory for PARSA AI Base Core."""

import mimetypes
import os
import secrets
import socket
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.types import Scope

from parsa_core.assistant import (
    AssistantChatRequest,
    AssistantChatResponse,
    ParsaVisionAssistant,
)
from parsa_core.audio import AudioCapabilities, OfflineTTSEngine, SpeechRequest
from parsa_core.config import Settings, settings
from parsa_core.edition_manager import EditionManager, PackEditionStatus
from parsa_core.hardware import HardwareProfile, detect_hardware
from parsa_core.model_manager import ModelManager, ModelStatus
from parsa_core.pack_api import Edition, PackLoader, PackMetadata

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/manifest+json", ".webmanifest")


class SafeStaticFiles(StaticFiles):
    """StaticFiles subclass enforcing standard JS/CSS MIME types on all Windows PCs."""

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        suffix = Path(full_path).suffix.lower()
        if suffix in {".js", ".mjs"}:
            response.headers["content-type"] = "application/javascript; charset=utf-8"
        elif suffix == ".css":
            response.headers["content-type"] = "text/css; charset=utf-8"
        elif suffix == ".webmanifest":
            response.headers["content-type"] = "application/manifest+json; charset=utf-8"
        return response


class EditionUpdateRequest(BaseModel):
    """Payload for admin edition update."""

    edition: Edition


class LicenseActivateRequest(BaseModel):
    """Payload for customer offline Pro license activation."""

    license_key: str


class NetworkAccessInfo(BaseModel):
    """Local and Wi-Fi URLs for connecting desktop and mobile (iOS/Android) clients."""

    port: int
    local_url: str
    mobile_urls: list[str]


def get_local_network_urls(port: int) -> NetworkAccessInfo:
    """Discover LAN IPv4 addresses so iOS and Android devices on Wi-Fi can connect."""
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = str(info[4][0])
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            primary_ip = str(sock.getsockname()[0])
            if not primary_ip.startswith("127.") and primary_ip not in ips:
                ips.insert(0, primary_ip)
    except OSError:
        pass

    mobile_urls = [f"http://{ip}:{port}" for ip in ips]
    return NetworkAccessInfo(
        port=port,
        local_url=f"http://127.0.0.1:{port}",
        mobile_urls=mobile_urls,
    )


def _resolve_web_dist(configured_dir: str) -> Path:
    """Locate compiled Web UI assets in development or PyInstaller .exe bundle."""
    candidates: list[Path] = [Path(configured_dir), Path("web_dist")]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, Path(meipass) / "web_dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return Path(configured_dir)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage startup and shutdown lifecycle of the core platform."""
    app.state.hardware = detect_hardware()
    yield


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the PARSA AI FastAPI application."""
    cfg = app_settings or settings
    model_manager = ModelManager(models_dir=cfg.models_dir)
    edition_manager = EditionManager(db_path=cfg.db_path)
    tts_engine = OfflineTTSEngine(models_dir=cfg.models_dir)
    assistant = ParsaVisionAssistant(models_dir=cfg.models_dir)
    pack_loader = PackLoader(
        packs_dir=cfg.packs_dir,
        model_manager=model_manager,
        edition_gate=edition_manager.check_access,
    )

    app = FastAPI(
        title=cfg.app_name,
        description=cfg.app_tagline,
        version=cfg.version,
        lifespan=lifespan,
    )
    app.state.model_manager = model_manager
    app.state.edition_manager = edition_manager
    app.state.tts_engine = tts_engine
    app.state.assistant = assistant
    app.state.pack_loader = pack_loader

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    pack_loader.discover_packs()
    pack_loader.mount_packs(app)

    @app.get("/health", tags=["system"])
    async def health_check() -> dict[str, str]:
        return {
            "status": "ok",
            "service": cfg.app_name,
            "version": cfg.version,
        }

    @app.get("/api/v1/info", tags=["system"])
    async def platform_info() -> dict[str, object]:
        return {
            "name": cfg.app_name,
            "tagline": cfg.app_tagline,
            "version": cfg.version,
            "architecture": "Shared Base Core + Capability Packs + Tiered Editions",
            "loaded_packs": [meta.pack_id for meta in pack_loader.list_metadata()],
        }

    @app.get("/api/v1/system/hardware", response_model=HardwareProfile, tags=["system"])
    async def system_hardware() -> HardwareProfile:
        return detect_hardware()

    @app.get("/api/v1/system/network", response_model=NetworkAccessInfo, tags=["system"])
    async def system_network() -> NetworkAccessInfo:
        return get_local_network_urls(cfg.port)

    @app.get("/api/v1/system/models", response_model=list[ModelStatus], tags=["system"])
    async def system_models() -> list[ModelStatus]:
        return model_manager.list_models()

    @app.post(
        "/api/v1/assistant/chat",
        response_model=AssistantChatResponse,
        tags=["assistant"],
    )
    async def assistant_chat(payload: AssistantChatRequest) -> AssistantChatResponse:
        return assistant.chat(payload)

    @app.get("/api/v1/audio/status", response_model=AudioCapabilities, tags=["audio"])
    async def audio_status() -> AudioCapabilities:
        return tts_engine.get_capabilities()

    @app.post("/api/v1/audio/speak", tags=["audio"])
    async def audio_speak(payload: SpeechRequest) -> Response:
        try:
            wav_bytes, backend_used = tts_engine.speak(
                text=payload.text,
                lang=payload.lang,
                rate=payload.rate,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"X-TTS-Backend": backend_used},
        )

    @app.get("/api/v1/packs", response_model=list[PackMetadata], tags=["packs"])
    async def list_packs() -> list[PackMetadata]:
        return pack_loader.list_metadata()

    @app.get("/api/v1/editions", response_model=list[PackEditionStatus], tags=["editions"])
    async def list_editions() -> list[PackEditionStatus]:
        pack_ids = [meta.pack_id for meta in pack_loader.list_metadata()]
        return edition_manager.list_editions(pack_ids)

    @app.post(
        "/api/v1/editions/activate",
        response_model=list[PackEditionStatus],
        tags=["editions"],
    )
    async def activate_license(payload: LicenseActivateRequest) -> list[PackEditionStatus]:
        pack_ids = [meta.pack_id for meta in pack_loader.list_metadata()]
        try:
            return edition_manager.activate_license(
                license_key=payload.license_key,
                secret=cfg.license_secret,
                available_pack_ids=pack_ids,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/v1/editions/{pack_id}", response_model=PackEditionStatus, tags=["editions"])
    async def update_edition(
        pack_id: str,
        payload: EditionUpdateRequest,
        x_admin_key: Annotated[str | None, Header()] = None,
    ) -> PackEditionStatus:
        if not x_admin_key or not secrets.compare_digest(x_admin_key, cfg.admin_api_key):
            raise HTTPException(
                status_code=401,
                detail="کلید امنیتی مدیر (X-Admin-Key) نامعتبر یا ارسال نشده است.",
            )
        if pack_loader.get_pack(pack_id) is None:
            raise HTTPException(status_code=404, detail=f"Pack '{pack_id}' not found.")
        return edition_manager.set_edition(pack_id, payload.edition)

    dist_dir = _resolve_web_dist(cfg.web_dist_dir)
    index_file = dist_dir / "index.html"
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", SafeStaticFiles(directory=str(assets_dir)), name="web_assets")

    icon_192 = dist_dir / "icon-192.png"

    @app.get("/favicon.ico", include_in_schema=False)
    async def serve_favicon() -> Response:
        if icon_192.is_file():
            return FileResponse(str(icon_192), media_type="image/png")
        return Response(status_code=204)

    for pwa_file in ("manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png"):
        candidate = dist_dir / pwa_file
        if candidate.is_file():

            def _make_static_route(file_path: Path):
                async def _serve_file() -> FileResponse:
                    suffix = file_path.suffix.lower()
                    media = None
                    if suffix == ".js":
                        media = "application/javascript; charset=utf-8"
                    elif suffix == ".webmanifest":
                        media = "application/manifest+json; charset=utf-8"
                    return FileResponse(str(file_path), media_type=media)

                return _serve_file

            app.add_api_route(
                f"/{pwa_file}",
                _make_static_route(candidate),
                methods=["GET"],
                include_in_schema=False,
            )

    if index_file.is_file():

        @app.get("/", include_in_schema=False)
        async def serve_spa_root() -> FileResponse:
            return FileResponse(str(index_file), media_type="text/html; charset=utf-8")

    return app
''',
    "products/pack_vision_qa/pack.py": '''"""Reference Pack implementation: pack_vision_qa with Free/Pro commercial tiers."""

import time
from collections import Counter
from pathlib import Path
from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from parsa_core.config import settings
from parsa_core.hardware import detect_hardware
from parsa_core.model_manager import ModelSpec
from parsa_core.pack_api import Edition, EditionGateFn, PackInterface, TaskType
from parsa_core.pipeline import decode_image_bytes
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
    """Structured Persian Vision QA response."""

    pack_id: str
    question: str
    answer_fa: str
    image_width: int
    image_height: int
    lighting_status: str = "متعادل"
    detected_objects: list[DetectedObject]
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
        names = "، ".join(f"{obj.label_fa} ({int(obj.confidence * 100)}%)" for obj in objects)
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
    version = "1.1.0"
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
            brightness = float(np.mean(img_bgr))
            lighting = (
                "روشن" if brightness >= 140 else ("تاریک" if brightness < 70 else "متعادل")
            )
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
                inference_mode = "onnx_multi_yolo"
                selected_id: str | None = selected_spec.model_id
            else:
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
                detected_objects=detected,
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
            brightness = float(np.mean(img_bgr))
            lighting = (
                "روشن" if brightness >= 140 else ("تاریک" if brightness < 70 else "متعادل")
            )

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
                f"=== گزارش تحلیلی PARSA AI Pro ===\\n"
                f"پرسش: {question}\\n"
                f"ابعاد تصویر: {width}x{height} پیکسل | وضعیت نور: {lighting}\\n"
                f"مدل پردازشی: {selected_id or 'تحلیل پایه'}\\n"
                f"تعداد کل اشیا: {len(detected)} | میانگین اطمینان: {int(avg_conf * 100)}%\\n"
                f"تفکیک اقلام: {counts_summary}\\n"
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
''',
    "clients/web_ui/src/QrCode.tsx": """import { useMemo } from "react";

// Pure offline ISO-18004 QR Code Version 3-L (29x29) SVG generator
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) {
    GF_EXP[i] = GF_EXP[i - 255];
  }
})();

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree: number): Uint8Array {
  let poly = new Uint8Array([1]);
  for (let i = 0; i < degree; i++) {
    const next = new Uint8Array(poly.length + 1);
    const factor = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function computeReedSolomon(data: Uint8Array, ecCount: number): Uint8Array {
  const gen = rsGeneratorPoly(ecCount);
  const buf = new Uint8Array(data.length + ecCount);
  buf.set(data);
  for (let i = 0; i < data.length; i++) {
    const coef = buf[i];
    if (coef !== 0) {
      for (let j = 0; j < gen.length; j++) {
        buf[i + j] ^= gfMul(gen[j], coef);
      }
    }
  }
  return buf.slice(data.length);
}

function buildQrMatrixV3L(text: string): boolean[][] {
  const size = 29;
  const dataCapacity = 55;
  const ecCount = 15;

  const bytes = new TextEncoder().encode(text).slice(0, 53);
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
  };

  pushBits(0b0100, 4); // Byte mode
  pushBits(bytes.length, 8);
  for (const b of bytes) pushBits(b, 8);
  pushBits(0, Math.min(4, dataCapacity * 8 - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);

  const codewords = new Uint8Array(dataCapacity);
  for (let i = 0; i < bits.length / 8; i++) {
    let byteVal = 0;
    for (let b = 0; b < 8; b++) byteVal = (byteVal << 1) | bits[i * 8 + b];
    codewords[i] = byteVal;
  }
  const pads = [0xec, 0x11];
  for (let i = bits.length / 8, p = 0; i < dataCapacity; i++, p++) {
    codewords[i] = pads[p % 2];
  }

  const ecBytes = computeReedSolomon(codewords, ecCount);
  const allBytes = new Uint8Array(dataCapacity + ecCount);
  allBytes.set(codewords);
  allBytes.set(ecBytes, dataCapacity);

  const matrix: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));
  const reserved: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));

  const setMod = (r: number, c: number, dark: boolean) => {
    if (r >= 0 && r < size && c >= 0 && c < size) {
      matrix[r][c] = dark;
      reserved[r][c] = true;
    }
  };

  const placeFinder = (top: number, left: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const inRing = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const inCore = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        setMod(top + dr, left + dc, inOuter && (inRing || inCore));
      }
    }
  };

  placeFinder(0, 0);
  placeFinder(0, size - 7);
  placeFinder(size - 7, 0);

  // Alignment pattern at (22, 22) for Version 3
  for (let dr = -2; dr <= 2; dr++) {
    for (let dc = -2; dc <= 2; dc++) {
      const dark = Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0);
      setMod(22 + dr, 22 + dc, dark);
    }
  }

  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    setMod(6, i, i % 2 === 0);
    setMod(i, 6, i % 2 === 0);
  }

  // Dark module + Format info for EC=L, Mask=0 (0x77C4)
  setMod(21, 8, true);
  const fmt = 0x77c4;
  const fmtBits = Array.from({ length: 15 }, (_, i) => ((fmt >> (14 - i)) & 1) === 1);
  const coords1: [number, number][] = [
    [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
    [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8]
  ];
  const coords2: [number, number][] = [
    [28, 8], [27, 8], [26, 8], [25, 8], [24, 8], [23, 8], [22, 8],
    [8, 21], [8, 22], [8, 23], [8, 24], [8, 25], [8, 26], [8, 27], [8, 28]
  ];
  for (let i = 0; i < 15; i++) {
    setMod(coords1[i][0], coords1[i][1], fmtBits[i]);
    setMod(coords2[i][0], coords2[i][1], fmtBits[i]);
  }

  // Zig-zag bit placement with Mask 0: (r + c) % 2 === 0
  let bitIdx = 0;
  const totalBits = allBytes.length * 8;
  let up = true;
  for (let col = size - 1; col > 0; col -= 2) {
    if (col === 6) col--;
    for (let step = 0; step < size; step++) {
      const row = up ? size - 1 - step : step;
      for (const dc of [0, -1]) {
        const c = col + dc;
        if (!reserved[row][c]) {
          let bit = false;
          if (bitIdx < totalBits) {
            const byteVal = allBytes[bitIdx >> 3];
            bit = ((byteVal >> (7 - (bitIdx & 7))) & 1) === 1;
            bitIdx++;
          }
          if ((row + c) % 2 === 0) bit = !bit;
          matrix[row][c] = bit;
        }
      }
    }
    up = !up;
  }
  return matrix;
}

export function QrCodeSvg({ value, size = 136 }: { value: string; size?: number }) {
  const matrix = useMemo(() => buildQrMatrixV3L(value), [value]);
  const quiet = 3;
  const dim = matrix.length + quiet * 2;

  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${dim} ${dim}`}
      style={{
        background: "#ffffff",
        borderRadius: 10,
        padding: 4,
        display: "block",
        flexShrink: 0
      }}
      aria-label={`QR Code: ${value}`}
    >
      <rect x={0} y={0} width={dim} height={dim} fill="#ffffff" />
      {matrix.map((row, r) =>
        row.map((dark, c) =>
          dark ? (
            <rect
              key={`${r}-${c}`}
              x={c + quiet}
              y={r + quiet}
              width={1}
              height={1}
              fill="#070b14"
            />
          ) : null
        )
      )}
    </svg>
  );
}
""",
    "clients/web_ui/src/AnnotatedCanvas.tsx": """import { useEffect, useRef } from "react";
import { DetectedObject } from "./api";

const BOX_COLORS = ["#38bdf8", "#a855f7", "#10b981", "#f59e0b", "#f43f5e", "#06b6d4"];

export function drawDetectionsOnContext(
  ctx: CanvasRenderingContext2D,
  detections: DetectedObject[],
  scaleX: number,
  scaleY: number
) {
  detections.forEach((det, idx) => {
    if (!det.bbox_xywh || det.bbox_xywh.length !== 4) return;
    const [bx, by, bw, bh] = det.bbox_xywh;
    const x = bx * scaleX;
    const y = by * scaleY;
    const w = bw * scaleX;
    const h = bh * scaleY;
    const color = BOX_COLORS[idx % BOX_COLORS.length];

    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(2.5, Math.round(scaleX * 2.5));
    ctx.strokeRect(x, y, w, h);

    const label = `${det.label_fa} (${Math.round(det.confidence * 100)}%)`;
    const fontSize = Math.max(13, Math.round(14 * Math.max(scaleX, 0.85)));
    ctx.font = `700 ${fontSize}px Vazirmatn, Tahoma, sans-serif`;
    const textWidth = ctx.measureText(label).width;
    const padX = 8;
    const badgeH = fontSize + 10;
    const badgeW = textWidth + padX * 2;
    const badgeY = y - badgeH >= 0 ? y - badgeH : y;

    ctx.fillStyle = color;
    ctx.fillRect(x, badgeY, badgeW, badgeH);

    ctx.fillStyle = "#070b14";
    ctx.textBaseline = "middle";
    ctx.fillText(label, x + padX, badgeY + badgeH / 2);
  });
}

export function AnnotatedImageViewer({
  imageUrl,
  detections
}: {
  imageUrl: string;
  detections: DetectedObject[];
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const img = new Image();
    img.onload = () => {
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0);
      drawDetectionsOnContext(ctx, detections, 1, 1);
    };
    img.src = imageUrl;
  }, [imageUrl, detections]);

  function handleDownloadAnnotated() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const link = document.createElement("a");
    link.download = "parsa-ai-detected.png";
    link.href = canvas.toDataURL("image/png");
    link.click();
  }

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <canvas
        ref={canvasRef}
        style={{
          maxWidth: "100%",
          maxHeight: 360,
          borderRadius: 12,
          border: "1px solid rgba(56, 189, 248, 0.35)",
          objectFit: "contain"
        }}
      />
      {detections.length > 0 && (
        <div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleDownloadAnnotated}
          >
            دانلود تصویر علامت‌گذاری‌شده 🖼️
          </button>
        </div>
      )}
    </div>
  );
}
""",
    "clients/web_ui/src/api.ts": """const API_BASE =
  window.location.port === "5173" ? "http://127.0.0.1:8765" : "";

export interface PlatformInfo {
  name: string;
  tagline: string;
  version: string;
  architecture: string;
  loaded_packs: string[];
}

export interface HardwareProfile {
  os_name: string;
  os_version: string;
  cpu: {
    processor: string;
    architecture: string;
    physical_cores: number;
    logical_cores: number;
  };
  memory: {
    total_gb: number;
    available_gb: number;
    percent_used: number;
  };
  gpu: {
    available: boolean;
    name: string | null;
    vram_total_mb: number | null;
  };
  recommended_device: string;
}

export interface NetworkAccessInfo {
  port: number;
  local_url: string;
  mobile_urls: string[];
}

export interface PackMetadata {
  pack_id: string;
  name: string;
  version: string;
  task_type: string;
  supported_editions: ("free" | "pro")[];
  route_prefix: string;
  model_ids: string[];
}

export interface PackEditionStatus {
  pack_id: string;
  edition: "free" | "pro";
}

export interface VisionQAModelOption {
  model_id: string;
  filename: string;
  tier: "free" | "pro";
  description_fa: string;
  installed: boolean;
}

export interface DetectedObject {
  label_en: string;
  label_fa: string;
  confidence: number;
  bbox_xywh: number[];
}

export interface VisionQAResponse {
  pack_id: string;
  question: string;
  answer_fa: string;
  image_width: number;
  image_height: number;
  lighting_status: string;
  detected_objects: DetectedObject[];
  inference_mode: string;
  selected_model_id: string | null;
  elapsed_ms: number;
}

export interface ProVisionReport {
  pack_id: string;
  edition: string;
  total_objects: number;
  counts_by_label_fa: Record<string, number>;
  average_confidence: number;
  lighting_status: string;
  resolution: string;
  selected_model_id: string | null;
  executive_summary_fa: string;
  report_text_fa: string;
  elapsed_ms: number;
}

export interface AssistantMessage {
  role: "user" | "assistant";
  content: string;
}

export interface SceneContextPayload {
  image_width: number;
  image_height: number;
  lighting_status: string;
  selected_model_id: string | null;
  detected_objects: DetectedObject[];
  last_answer_fa: string;
}

export interface AssistantChatResponse {
  reply_fa: string;
  engine_mode: string;
  suggestions_fa: string[];
  elapsed_ms: number;
}

export async function fetchInfo(): Promise<PlatformInfo> {
  const res = await fetch(`${API_BASE}/api/v1/info`);
  if (!res.ok) throw new Error("خطا در دریافت اطلاعات هسته");
  return res.json();
}

export async function fetchHardware(): Promise<HardwareProfile> {
  const res = await fetch(`${API_BASE}/api/v1/system/hardware`);
  if (!res.ok) throw new Error("خطا در دریافت مشخصات سخت‌افزار");
  return res.json();
}

export async function fetchNetworkInfo(): Promise<NetworkAccessInfo> {
  const res = await fetch(`${API_BASE}/api/v1/system/network`);
  if (!res.ok) throw new Error("خطا در دریافت آدرس شبکه");
  return res.json();
}

export async function fetchPacks(): Promise<PackMetadata[]> {
  const res = await fetch(`${API_BASE}/api/v1/packs`);
  if (!res.ok) throw new Error("خطا در دریافت لیست پک‌ها");
  return res.json();
}

export async function fetchEditions(): Promise<PackEditionStatus[]> {
  const res = await fetch(`${API_BASE}/api/v1/editions`);
  if (!res.ok) throw new Error("خطا در دریافت وضعیت نسخه‌ها");
  return res.json();
}

export async function fetchVisionQAModels(): Promise<VisionQAModelOption[]> {
  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/models`);
  if (!res.ok) throw new Error("خطا در دریافت لیست مدل‌های YOLO");
  return res.json();
}

export async function activateLicenseKey(
  licenseKey: string
): Promise<PackEditionStatus[]> {
  const res = await fetch(`${API_BASE}/api/v1/editions/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ license_key: licenseKey })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "کد لایسنس نامعتبر است" }));
    throw new Error(err.detail || "کد لایسنس نامعتبر است");
  }
  return res.json();
}

export async function analyzeVisionQA(
  file: File | Blob,
  question: string,
  modelId: string = "auto"
): Promise<VisionQAResponse> {
  const formData = new FormData();
  formData.append("image", file, "frame.jpg");
  formData.append("question", question);
  formData.append("model_id", modelId);

  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/analyze`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "خطا در تحلیل تصویر" }));
    throw new Error(err.detail || "خطا در تحلیل تصویر");
  }
  return res.json();
}

export async function generateProVisionReport(
  file: File | null,
  question: string,
  modelId: string = "auto"
): Promise<ProVisionReport> {
  const formData = new FormData();
  if (file) {
    formData.append("image", file);
  }
  formData.append("question", question);
  formData.append("model_id", modelId);

  const res = await fetch(`${API_BASE}/api/v1/packs/pack_vision_qa/analyze-pro`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "این قابلیت مخصوص نسخه Pro است" }));
    throw new Error(err.detail || "این قابلیت مخصوص نسخه Pro است");
  }
  return res.json();
}

export async function chatWithVisionAssistant(
  message: string,
  history: AssistantMessage[],
  scene: SceneContextPayload | null
): Promise<AssistantChatResponse> {
  const res = await fetch(`${API_BASE}/api/v1/assistant/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history, scene })
  });
  if (!res.ok) throw new Error("خطا در ارتباط با دستیار هوشمند");
  return res.json();
}

export async function synthesizeSpeechUrl(text: string): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/audio/speak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, lang: "fa", rate: 1.0 })
  });
  if (!res.ok) throw new Error("خطا در تولید صدای پاسخ");
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
""",
    "clients/web_ui/src/App.tsx": """import { useEffect, useRef, useState } from "react";
import { AnnotatedImageViewer, drawDetectionsOnContext } from "./AnnotatedCanvas";
import {
  activateLicenseKey,
  analyzeVisionQA,
  AssistantMessage,
  chatWithVisionAssistant,
  fetchEditions,
  fetchHardware,
  fetchInfo,
  fetchNetworkInfo,
  fetchPacks,
  fetchVisionQAModels,
  generateProVisionReport,
  HardwareProfile,
  NetworkAccessInfo,
  PackEditionStatus,
  PackMetadata,
  PlatformInfo,
  ProVisionReport,
  SceneContextPayload,
  synthesizeSpeechUrl,
  VisionQAModelOption,
  VisionQAResponse
} from "./api";
import { QrCodeSvg } from "./QrCode";

export default function App() {
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [networkInfo, setNetworkInfo] = useState<NetworkAccessInfo | null>(null);
  const [packs, setPacks] = useState<PackMetadata[]>([]);
  const [editions, setEditions] = useState<Record<string, "free" | "pro">>({});
  const [yoloModels, setYoloModels] = useState<VisionQAModelOption[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string>("auto");

  const [licenseInput, setLicenseInput] = useState("");
  const [licenseSuccess, setLicenseSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Mode: static image vs live camera stream
  const [visionTab, setVisionTab] = useState<"photo" | "live">("photo");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [question, setQuestion] = useState("در این تصویر چه می‌بینی؟");
  const [qaResult, setQaResult] = useState<VisionQAResponse | null>(null);
  const [proReport, setProReport] = useState<ProVisionReport | null>(null);
  const [loadingQA, setLoadingQA] = useState(false);
  const [loadingPro, setLoadingPro] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);

  // Live camera refs & state
  const [liveActive, setLiveActive] = useState(false);
  const [facingMode, setFacingMode] = useState<"environment" | "user">("environment");
  const [liveStats, setLiveStats] = useState<string>("");
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const liveOverlayRef = useRef<HTMLCanvasElement | null>(null);
  const liveLoopFlagRef = useRef<boolean>(false);

  // Specialized Vision Chat Assistant state
  const [chatMessages, setChatMessages] = useState<AssistantMessage[]>([
    {
      role: "assistant",
      content:
        "سلام! من دستیار هوشمند بینایی PARSA AI هستم. یک تصویر تحلیل کنید یا دوربین زنده را روشن کنید تا درباره اشیا، تعداد و موقعیت آن‌ها گفت‌وگو کنیم."
    }
  ]);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatSuggestions, setChatSuggestions] = useState<string[]>([
    "تعداد دقیق هر شیء در تصویر چقدر است؟",
    "اشیا در کدام قسمت تصویر قرار دارند؟",
    "کدام شیء از همه بزرگ‌تر یا نزدیک‌تر است؟"
  ]);

  const [deferredInstallPrompt, setDeferredInstallPrompt] = useState<any>(null);
  const galleryInputRef = useRef<HTMLInputElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);

  async function loadDashboard() {
    try {
      setError(null);
      const [infoData, hwData, netData, packsData, editionsData, modelsData] = await Promise.all([
        fetchInfo(),
        fetchHardware(),
        fetchNetworkInfo().catch(() => null),
        fetchPacks(),
        fetchEditions(),
        fetchVisionQAModels().catch(() => [])
      ]);
      setInfo(infoData);
      setHardware(hwData);
      setNetworkInfo(netData);
      setPacks(packsData);
      setYoloModels(modelsData);
      const map: Record<string, "free" | "pro"> = {};
      editionsData.forEach((item: PackEditionStatus) => {
        map[item.pack_id] = item.edition;
      });
      setEditions(map);
    } catch {
      setError("ارتباط با سرور PARSA AI برقرار نشد. مطمئن شوید برنامه در حال اجراست.");
    }
  }

  useEffect(() => {
    loadDashboard();
    const handler = (e: Event) => {
      e.preventDefault();
      setDeferredInstallPrompt(e);
    };
    window.addEventListener("beforeinstallprompt", handler);
    return () => {
      window.removeEventListener("beforeinstallprompt", handler);
      stopLiveCamera();
    };
  }, []);

  async function handleInstallPWA() {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice.catch(() => {});
    setDeferredInstallPrompt(null);
  }

  async function speakPersianText(text: string) {
    setIsSpeaking(true);
    try {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = "fa-IR";
        utterance.onend = () => setIsSpeaking(false);
        utterance.onerror = () => setIsSpeaking(false);
        window.speechSynthesis.speak(utterance);
      }
      const audioUrl = await synthesizeSpeechUrl(text);
      const audio = new Audio(audioUrl);
      audio.onended = () => {
        setIsSpeaking(false);
        URL.revokeObjectURL(audioUrl);
      };
      await audio.play().catch(() => setIsSpeaking(false));
    } catch {
      setIsSpeaking(false);
    }
  }

  function stopLiveCamera() {
    liveLoopFlagRef.current = false;
    setLiveActive(false);
    const video = videoRef.current;
    if (video && video.srcObject) {
      const tracks = (video.srcObject as MediaStream).getTracks();
      tracks.forEach((t) => t.stop());
      video.srcObject = null;
    }
  }

  async function startLiveCamera(mode: "environment" | "user" = facingMode) {
    stopLiveCamera();
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("مرورگر یا اتصال فعلی اجازه دسترسی به دوربین زنده را نمی‌دهد.");
      return;
    }
    try {
      setError(null);
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: mode, width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false
      });
      const video = videoRef.current;
      if (!video) return;
      video.srcObject = stream;
      await video.play();
      setLiveActive(true);
      liveLoopFlagRef.current = true;
      runLiveDetectionLoop();
    } catch {
      setError("دسترسی به دوربین رد شد یا دوربینی روی این دستگاه متصل نیست.");
    }
  }

  async function runLiveDetectionLoop() {
    const captureCanvas = document.createElement("canvas");
    while (liveLoopFlagRef.current) {
      const video = videoRef.current;
      const overlay = liveOverlayRef.current;
      if (!video || !overlay || video.readyState < 2) {
        await new Promise((r) => setTimeout(r, 250));
        continue;
      }
      const vw = video.videoWidth || 640;
      const vh = video.videoHeight || 480;
      captureCanvas.width = vw;
      captureCanvas.height = vh;
      const capCtx = captureCanvas.getContext("2d");
      if (!capCtx) break;
      capCtx.drawImage(video, 0, 0, vw, vh);

      const blob: Blob | null = await new Promise((resolve) =>
        captureCanvas.toBlob((b) => resolve(b), "image/jpeg", 0.78)
      );
      if (!blob || !liveLoopFlagRef.current) break;

      try {
        const res = await analyzeVisionQA(blob, "پایش زنده دوربین", selectedModelId);
        if (!liveLoopFlagRef.current) break;
        setQaResult(res);
        setLiveStats(
          `${res.detected_objects.length} شیء • مدل: ${res.selected_model_id ?? "پایه"} • ${res.elapsed_ms} ms`
        );

        overlay.width = vw;
        overlay.height = vh;
        const oCtx = overlay.getContext("2d");
        if (oCtx) {
          oCtx.clearRect(0, 0, vw, vh);
          drawDetectionsOnContext(oCtx, res.detected_objects, 1, 1);
        }
      } catch {
        // Keep loop resilient on transient frame errors
      }
      await new Promise((r) => setTimeout(r, 220));
    }
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0] ?? null;
    setSelectedFile(file);
    setQaResult(null);
    setProReport(null);
    if (file) {
      setPreviewUrl(URL.createObjectURL(file));
    } else {
      setPreviewUrl(null);
    }
  }

  async function handleActivateLicense(e: React.FormEvent) {
    e.preventDefault();
    if (!licenseInput.trim()) return;
    try {
      setError(null);
      setLicenseSuccess(null);
      const updatedList = await activateLicenseKey(licenseInput.trim());
      setEditions((prev) => {
        const next = { ...prev };
        updatedList.forEach((item) => {
          next[item.pack_id] = item.edition;
        });
        return next;
      });
      setLicenseInput("");
      setLicenseSuccess("نسخه حرفه‌ای (PRO) با موفقیت فعال شد!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در فعال‌سازی لایسنس");
    }
  }

  async function handleAnalyze(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    setLoadingQA(true);
    setError(null);
    try {
      const res = await analyzeVisionQA(selectedFile, question, selectedModelId);
      setQaResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در تحلیل تصویر");
    } finally {
      setLoadingQA(false);
    }
  }

  async function handleProReport() {
    setLoadingPro(true);
    setError(null);
    try {
      const report = await generateProVisionReport(selectedFile, question, selectedModelId);
      setProReport(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "خطا در دریافت گزارش Pro");
    } finally {
      setLoadingPro(false);
    }
  }

  async function sendChatPrompt(textToSend: string) {
    const trimmed = textToSend.trim();
    if (!trimmed || chatLoading) return;

    const nextHistory: AssistantMessage[] = [
      ...chatMessages,