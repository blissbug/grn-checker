from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Model policy
    model_provider: Literal["ollama", "gemini", "replay"] = "gemini"
    cloud_fallback_enabled: bool = False
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = 900.0
    ollama_num_ctx: int = 8192
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 120.0

    # Runtime
    data_dir: Path = Path("data")
    fixtures_dir: Path = REPO_ROOT / "fixtures"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_mb: float = 15.0
    max_pdf_pages: int = 12

    # Deterministic matching and bounded investigator
    fuzzy_threshold: float = 0.62
    agent_tool_budget: int = 5
    agent_timeout_seconds: float = 45.0
    agent_max_turns: int = 8

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def active_model(self) -> str:
        if self.model_provider == "ollama":
            return self.ollama_model
        if self.model_provider == "gemini":
            return self.gemini_model
        return "fixture-replay"

    @property
    def data_path(self) -> Path:
        path = self.data_dir
        if not path.is_absolute():
            path = REPO_ROOT / path
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
