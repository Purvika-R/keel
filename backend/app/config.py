from pathlib import Path
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://keel_ap:keel_ap_dev_password@localhost:5433/keel_ap"
    jwt_secret_key: str = "keel-ap-dev-secret-key-2026-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    llm_provider: str = "ollama"
    llm_model: str = "qwen2.5:3b"
    llm_base_url: str = "http://localhost:11434"
    embedding_provider: str = "ollama"
    embedding_model: str = "nomic-embed-text:latest"
    embedding_dim: int = 768

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"

    upload_dir: str = str(ROOT_DIR / "backend" / "storage" / "invoices")
    tesseract_cmd: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_bytes: int = Field(default=15 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    return settings
