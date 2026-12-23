from __future__ import annotations

import copy
import time
from typing import Any

import httpx

from .base import LLMRequest, LLMResult, ModelProvider, ProviderError
from .ollama import parse_json_object


def _resolve(node: Any, defs: dict[str, Any]) -> Any:
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        name = str(node["$ref"]).split("/")[-1]
        return _resolve(copy.deepcopy(defs.get(name, {})), defs)
    return node


def gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert a Pydantic JSON schema into Gemini's supported responseSchema subset."""
    defs = schema.get("$defs") or {}

    def convert(node: Any) -> Any:
        node = _resolve(node, defs)
        if not isinstance(node, dict):
            return node
        if "anyOf" in node:
            variants = [v for v in node["anyOf"] if not (isinstance(v, dict) and v.get("type") == "null")]
            nullable = len(variants) != len(node["anyOf"])
            if len(variants) == 1:
                out = convert(variants[0])
                if nullable:
                    out["nullable"] = True
                if node.get("description") and "description" not in out:
                    out["description"] = node["description"]
                return out
            converted = [convert(v) for v in variants]
            if nullable:
                converted.append({"type": "null"})
            out = {"anyOf": converted}
            if node.get("description"):
                out["description"] = node["description"]
            return out
        if "oneOf" in node:
            variants = [v for v in node["oneOf"] if not (isinstance(v, dict) and v.get("type") == "null")]
            nullable = len(variants) != len(node["oneOf"])
            converted = [convert(v) for v in variants]
            if nullable and len(converted) == 1:
                out = converted[0]
                out["nullable"] = True
            else:
                out = {"anyOf": converted}
            if node.get("description"):
                out["description"] = node["description"]
            return out

        out: dict[str, Any] = {}
        raw_type = node.get("type")
        nullable = False
        if isinstance(raw_type, list):
            non_null = [t for t in raw_type if t != "null"]
            nullable = len(non_null) != len(raw_type)
            raw_type = non_null[0] if len(non_null) == 1 else None
        if raw_type is not None:
            out["type"] = raw_type
        if nullable:
            out["nullable"] = True
        if "description" in node:
            out["description"] = node["description"]
        if "enum" in node:
            out["enum"] = node["enum"]
        if "const" in node:
            out["enum"] = [node["const"]]
        if "format" in node and node["format"] in ("date-time", "date", "time"):
            out["format"] = node["format"]

        if isinstance(node.get("properties"), dict):
            out["type"] = "object"
            out["properties"] = {key: convert(value) for key, value in node["properties"].items()}
            required = [key for key in node.get("required", []) if key in node["properties"]]
            if required:
                out["required"] = required
        elif raw_type == "array" or "items" in node:
            out["type"] = "array"
            if "items" in node:
                out["items"] = convert(node["items"])
        return out

    return convert(schema)


class GeminiProvider(ModelProvider):
    name = "gemini"
    cloud = True

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 120.0,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")

    def generate(self, request: LLMRequest) -> LLMResult:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not configured; Gemini cannot be used.")
        payload = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": gemini_schema(request.schema.model_json_schema()),
                "maxOutputTokens": 8192,
            },
        }
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{self.base_url}/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key, "content-type": "application/json"},
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"Gemini timed out after {self.timeout_seconds:g}s.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini request failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            detail = response.text[:400].strip()
            raise ProviderError(f"Gemini returned HTTP {response.status_code}: {detail}")
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError("Gemini returned a non-JSON HTTP response.") from exc
        candidates = body.get("candidates") or []
        if not candidates:
            block = (body.get("promptFeedback") or {}).get("blockReason")
            raise ProviderError(f"Gemini returned no candidates{f' (blocked: {block})' if block else ''}.")
        candidate = candidates[0]
        finish = candidate.get("finishReason")
        parts = ((candidate.get("content") or {}).get("parts")) or []
        content = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if finish and finish not in ("STOP", "MAX_TOKENS"):
            raise ProviderError(f"Gemini stopped without a usable answer (finishReason={finish}).")
        if not content.strip():
            raise ProviderError("Gemini returned an empty response.")
        data = parse_json_object(content)
        usage = body.get("usageMetadata") or {}
        return LLMResult(
            data=data,
            raw_text=content,
            provider=self.name,
            model=str(body.get("modelVersion") or self.model),
            latency_ms=latency_ms,
            prompt_tokens=usage.get("promptTokenCount"),
            completion_tokens=usage.get("candidatesTokenCount"),
            cloud=True,
        )
