from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from .config import Settings
from .prompts import EXTRACTION_PROMPT_VERSION, EXTRACTION_SYSTEM, extraction_user
from .providers import (
    LLMRequest,
    LLMResult,
    ModelProvider,
    ProviderError,
    build_fallback_provider,
    build_primary_provider,
)
from .schemas import DocumentExtraction

EmitFn = Callable[[str, str, str, dict[str, Any]], None]


class ModelCallError(Exception):
    def __init__(self, provider: ModelProvider, message: str) -> None:
        super().__init__(message)
        self.provider = provider


class ExtractionFailed(Exception):
    pass


class _NonRetryableCallError(Exception):
    pass


class ModelGateway:
    """Single model boundary: schema validation, one retry, visible fallback."""

    def __init__(self, settings: Settings, emit: EmitFn) -> None:
        self.settings = settings
        self.emit = emit
        self.primary = build_primary_provider(settings)
        self.fallback = build_fallback_provider(settings)
        self.cloud_used = False
        self.providers_used: list[str] = []
        self.models_used: list[str] = []

    def _record_usage(self, result: LLMResult) -> None:
        if result.provider not in self.providers_used:
            self.providers_used.append(result.provider)
        if result.model not in self.models_used:
            self.models_used.append(result.model)
        if result.cloud:
            self.cloud_used = True

    def call_with_retry(
        self,
        provider: ModelProvider,
        request: LLMRequest,
        stage: str,
    ) -> tuple[BaseModel, LLMResult]:
        """Call one provider, retrying once only for schema/JSON validation failures."""
        last_error = ""
        for attempt in (1, 2):
            user = request.user
            if attempt == 2:
                user = (
                    request.user
                    + "\n\nYour previous response failed validation. Return a corrected JSON object only. "
                    + f"Validation error: {last_error}"
                )
            ctx = {**request.context, "attempt": attempt}
            self.emit(
                stage,
                "model_call",
                f"Calling {provider.name} · {provider.model} ({request.purpose}, attempt {attempt})",
                {
                    "provider": provider.name,
                    "model": provider.model,
                    "purpose": request.purpose,
                    "attempt": attempt,
                    "cloud": provider.cloud,
                    "context": {k: v for k, v in ctx.items() if k != "attempt"},
                    "prompt_system": request.system,
                    "prompt_user": user,
                    "prompt_version": EXTRACTION_PROMPT_VERSION if request.purpose == "extract_document" else None,
                },
            )
            started = time.perf_counter()
            try:
                result = provider.generate(
                    LLMRequest(
                        system=request.system,
                        user=user,
                        schema=request.schema,
                        purpose=request.purpose,
                        context=ctx,
                    )
                )
            except ProviderError as exc:
                message = str(exc)
                self.emit(
                    stage,
                    "model_error",
                    f"{provider.name} call failed: {message}",
                    {
                        "provider": provider.name,
                        "model": provider.model,
                        "purpose": request.purpose,
                        "attempt": attempt,
                        "cloud": provider.cloud,
                        "error": message,
                        "latency_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
                # Transport errors, missing models, and timeouts are not schema errors; do not retry them.
                lowered = message.lower()
                retryable = any(
                    token in lowered
                    for token in ("json", "empty response", "schema", "validation", "no usable answer")
                )
                if not retryable or attempt == 2:
                    raise ModelCallError(provider, message) from exc
                last_error = message
                continue
            except Exception as exc:  # defensive: provider bugs should still surface as readable errors
                message = f"{provider.name} provider error: {exc}"
                self.emit(
                    stage,
                    "model_error",
                    message,
                    {
                        "provider": provider.name,
                        "purpose": request.purpose,
                        "attempt": attempt,
                        "error": message,
                    },
                )
                raise ModelCallError(provider, message) from exc

            self._record_usage(result)
            try:
                validated = request.schema.model_validate(result.data)
            except ValidationError as exc:
                errors = exc.errors(include_url=False)
                brief = "; ".join(
                    f"{'.'.join(str(part) for part in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
                    for err in errors[:6]
                )
                self.emit(
                    stage,
                    "model_error",
                    f"{provider.name} response failed schema validation (attempt {attempt}): {brief}",
                    {
                        "provider": provider.name,
                        "model": result.model,
                        "purpose": request.purpose,
                        "attempt": attempt,
                        "cloud": result.cloud,
                        "validation_errors": errors[:12],
                        "raw_text": result.raw_text,
                        "latency_ms": result.latency_ms,
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                    },
                )
                last_error = brief
                if attempt == 2:
                    raise ModelCallError(provider, f"{provider.name} returned schema-invalid output: {brief}") from exc
                continue

            self.emit(
                stage,
                "model_result",
                f"{provider.name} · {result.model} returned schema-valid output in {result.latency_ms} ms",
                {
                    "provider": result.provider,
                    "model": result.model,
                    "purpose": request.purpose,
                    "attempt": attempt,
                    "cloud": result.cloud,
                    "latency_ms": result.latency_ms,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "raw_text": result.raw_text,
                    "parsed": validated.model_dump(mode="json"),
                },
            )
            return validated, result
        raise ModelCallError(provider, last_error or "Model call failed.")

    def _extract_with(self, provider: ModelProvider, role: str, pages: list[str], context: dict[str, Any]):
        request = LLMRequest(
            system=EXTRACTION_SYSTEM,
            user=extraction_user(role, pages),
            schema=DocumentExtraction,
            purpose="extract_document",
            context={**context, "role": role},
        )
        validated, result = self.call_with_retry(provider, request, "Extract")
        assert isinstance(validated, DocumentExtraction)
        return validated, result

    def extract_document(
        self, role: str, pages: list[str], context: dict[str, Any] | None = None
    ) -> tuple[DocumentExtraction, LLMResult]:
        context = context or {}
        try:
            return self._extract_with(self.primary, role, pages, context)
        except ModelCallError as primary_error:
            if self.fallback is None:
                raise ExtractionFailed(
                    f"{role.upper()} extraction failed with {self.primary.name}: {primary_error}"
                ) from primary_error
            self.emit(
                "Extract",
                "fallback_started",
                f"{self.primary.name} failed; escalating {role.upper()} extraction to {self.fallback.name} (cloud).",
                {
                    "from_provider": self.primary.name,
                    "to_provider": self.fallback.name,
                    "to_model": self.fallback.model,
                    "cloud": True,
                    "role": role,
                    "reason": str(primary_error),
                },
            )
            try:
                result = self._extract_with(self.fallback, role, pages, context)
            except ModelCallError as fallback_error:
                raise ExtractionFailed(
                    f"{role.upper()} extraction failed with {self.primary.name} ({primary_error}) "
                    f"and {self.fallback.name} ({fallback_error})."
                ) from fallback_error
            return result
