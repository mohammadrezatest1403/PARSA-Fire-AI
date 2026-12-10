"""FastAPI application factory for PARSA AI Base Core."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from parsa_core.config import Settings, settings
from parsa_core.hardware import HardwareProfile, detect_hardware
from parsa_core.model_manager import ModelManager, ModelStatus


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage startup and shutdown lifecycle of the core platform."""
    app.state.hardware = detect_hardware()
    yield


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the PARSA AI FastAPI application."""
    cfg = app_settings or settings
    model_manager = ModelManager(models_dir=cfg.models_dir)

    app = FastAPI(
        title=cfg.app_name,
        description=cfg.app_tagline,
        version=cfg.version,
        lifespan=lifespan,
    )
    app.state.model_manager = model_manager

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
            "loaded_packs": [],
        }

    @app.get("/api/v1/system/hardware", response_model=HardwareProfile, tags=["system"])
    async def system_hardware() -> HardwareProfile:
        return detect_hardware()

    @app.get("/api/v1/system/models", response_model=list[ModelStatus], tags=["system"])
    async def system_models() -> list[ModelStatus]:
        return model_manager.list_models()

    return app
