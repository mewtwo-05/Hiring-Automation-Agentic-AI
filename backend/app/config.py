"""Application configuration loaded from project root .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Centralized runtime settings for Phase 0+."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Hiring Automation Agentic AI"

    llm_primary_provider: Literal["gemini", "groq"] = "gemini"
    llm_fallback_provider: Literal["gemini", "groq", "none"] = "groq"

    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"

    database_url: str = "postgresql://hiring_user:hiring_pass@localhost:5432/hiring_automation"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    jwt_secret_key: str = "dev-only-change-me-in-prod-hiring-secret-key-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def masked_database_url(self) -> str:
        """Return DATABASE_URL with password masked for safe logging."""
        parsed = urlparse(self.database_url)
        if not parsed.password:
            return self.database_url
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        if parsed.username:
            netloc = f"{parsed.username}:***@{netloc}"
        return urlunparse(parsed._replace(netloc=netloc))


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
