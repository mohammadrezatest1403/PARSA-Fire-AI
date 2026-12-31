"""FastAPI application factory for PARSA AI Base Core."""

import mimetypes
import os
import secrets
import socket
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.types import Scope

from parsa_core.audio import AudioCapabilities, OfflineTTSEngine, SpeechRequest
from parsa_core.config import Settings, settings
from parsa_core.copilot import (
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotStatus,
    ParsaVisionCopilot,
)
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
    """Discover LAN IPv4 addresses prioritizing physical Wi-Fi/Ethernet adapters."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            primary_ip = str(sock.getsockname()[0])
            if not primary_ip.startswith(("127.", "169.254.")):
                ips.append(primary_ip)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = str(info[4][0])
            if ip.startswith(("127.", "169.254.")) or ip in ips:
                continue
            if ip.startswith(("192.168.", "10.")):
                ips.append(ip)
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
    vision_copilot = ParsaVisionCopilot(models_dir=cfg.models_dir)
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
    app.state.vision_copilot = vision_copilot
    app.state.pack_loader = pack_loader

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def protect_fire_smoke_mutations(request: Request, call_next: Callable) -> Response:
        """Require the configured administrator key for state-changing fire-pack API calls."""
        protected_prefix = "/api/v1/packs/pack_fire_smoke/"
        protected_methods = {"POST", "PUT", "PATCH", "DELETE"}
        if request.url.path.startswith(protected_prefix) and request.method.upper() in protected_methods:
            if not cfg.admin_api_key:
                return Response(
                    content='{"detail":"کلید مدیر پیکربندی نشده است؛ متغیر PARSA_ADMIN_API_KEY را تنظیم کنید."}',
                    status_code=503,
                    media_type="application/json",
                )
            supplied_key = request.headers.get("X-Admin-Key", "")
            if not supplied_key or not secrets.compare_digest(supplied_key, cfg.admin_api_key):
                return Response(
                    content='{"detail":"کلید مدیر نامعتبر یا ارسال نشده است."}',
                    status_code=401,
                    media_type="application/json",
                )
        return await call_next(request)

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

    @app.get("/api/v1/copilot/status", response_model=CopilotStatus, tags=["copilot"])
    async def copilot_status() -> CopilotStatus:
        return vision_copilot.get_status()

    @app.post("/api/v1/copilot/chat", response_model=CopilotChatResponse, tags=["copilot"])
    async def copilot_chat(payload: CopilotChatRequest) -> CopilotChatResponse:
        return vision_copilot.chat(payload)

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
        if not cfg.license_secret:
            raise HTTPException(
                status_code=503,
                detail="لایسنس سرور پیکربندی نشده است؛ متغیر PARSA_LICENSE_SECRET را تنظیم کنید.",
            )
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
        if not cfg.admin_api_key:
            raise HTTPException(
                status_code=503,
                detail="کلید مدیر پیکربندی نشده است؛ متغیر PARSA_ADMIN_API_KEY را تنظیم کنید.",
            )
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

            def _make_static_route(
                file_path: Path,
            ) -> Callable[[], Awaitable[FileResponse]]:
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
