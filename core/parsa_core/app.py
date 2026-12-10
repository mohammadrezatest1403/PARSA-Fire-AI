"""FastAPI application factory for PARSA AI Base Core."""

import secrets
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from parsa_core.config import Settings, settings
from parsa_core.edition_manager import EditionManager, PackEditionStatus
from parsa_core.hardware import HardwareProfile, detect_hardware
from parsa_core.model_manager import ModelManager, ModelStatus
from parsa_core.pack_api import Edition, PackLoader, PackMetadata


class EditionUpdateRequest(BaseModel):
    """Payload for admin edition update."""

    edition: Edition


class LicenseActivateRequest(BaseModel):
    """Payload for customer offline Pro license activation."""

    license_key: str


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

    @app.get("/api/v1/system/models", response_model=list[ModelStatus], tags=["system"])
    async def system_models() -> list[ModelStatus]:
        return model_manager.list_models()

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

    # Serve compiled React Web UI directly so production needs zero Node.js runtime
    dist_dir = Path(cfg.web_dist_dir)
    if not dist_dir.is_dir() and Path("web_dist").is_dir():
        dist_dir = Path("web_dist")

    index_file = dist_dir / "index.html"
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web_assets")

    if index_file.is_file():

        @app.get("/", include_in_schema=False)
        async def serve_spa_root() -> FileResponse:
            return FileResponse(str(index_file))

    return app
