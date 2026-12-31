"""Runtime configuration for PARSA Fire AI."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or defaults."""

    model_config = SettingsConfigDict(env_prefix="PARSA_", extra="ignore")

    app_name: str = "PARSA Fire AI"
    app_tagline: str = "سامانه هوشمند تشخیص زودهنگام آتش‌سوزی و دود"
    version: str = "1.0.0"
    host: str = "127.0.0.1"
    port: int = 8765
    models_dir: str = "models"
    packs_dir: str = "products"
    db_path: str = "parsa_ai.db"
    web_dist_dir: str = "clients/web_ui/dist"
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    admin_api_key: str = ""
    license_secret: str = ""


settings = Settings()
