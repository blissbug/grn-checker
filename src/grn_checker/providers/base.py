from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


class ProviderError(Exception):
    """A model call failed or returned unusable structured output."""


@dataclass
class LLMRequest:
    system: str
    user: str
    schema: type[BaseModel]
    purpose: str
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResult:
    data: dict[str, Any]
    raw_text: str
    provider: str
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cloud: bool = False


class ModelProvider:
    name: str = "base"
    model: str = "none"
    cloud: bool = False

    def generate(self, request: LLMRequest) -> LLMResult:  # pragma: no cover - interface
        raise NotImplementedError
