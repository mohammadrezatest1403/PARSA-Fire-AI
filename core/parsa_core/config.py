"""Central configuration for PARSA AI Core."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or defaults."""

    app_name: str = "PARSA AI"
    app_tagline: str = "هوش مصنوعی شخصی تو، روی دستگاه‌های خودت"
    version: str = "1.0.0"
    host: str = "127.0.0.1"
    port: int = 8765
    debug: bool = False
    models_dir: str = "models"
    packs_dir: str = "products"
    db_path: str = "parsa_ai.db"
    web_dist_dir: str = "clients/web_ui/dist"
    admin_api_key: str = "parsa-dev-admin-key"
    license_secret: str = "PARSA-AI-COMMERCIAL-SIGNING-KEY-2026"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8765",
    ]

    model_config = SettingsConfigDict(
        env_prefix="PARSA_",
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
