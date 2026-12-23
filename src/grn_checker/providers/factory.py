from __future__ import annotations

from ..config import Settings
from .base import ModelProvider, ProviderError
from .gemini import GeminiProvider
from .ollama import OllamaProvider, ReplayProvider


def make_provider(name: str, settings: Settings) -> ModelProvider:
    if name == "ollama":
        return OllamaProvider(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
            num_ctx=settings.ollama_num_ctx,
        )
    if name == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    if name == "replay":
        return ReplayProvider(fixtures_dir=settings.fixtures_dir)
    raise ProviderError(f"Unknown model provider '{name}'.")


def build_primary_provider(settings: Settings) -> ModelProvider:
    return make_provider(settings.model_provider, settings)


def build_fallback_provider(settings: Settings) -> ModelProvider | None:
    """Gemini fallback is used only when explicitly enabled and a key exists."""
    if not settings.cloud_fallback_enabled or not settings.gemini_api_key:
        return None
    if settings.model_provider in ("gemini", "replay"):
        return None
    return GeminiProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
