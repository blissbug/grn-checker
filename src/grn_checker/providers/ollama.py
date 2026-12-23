from __future__ import annotations

import json
import re
import time

import httpx

from .base import LLMRequest, LLMResult, ModelProvider, ProviderError


def parse_json_object(text: str) -> dict:
    """Parse a JSON object from model text, tolerating an accidental code fence."""
    if not text or not text.strip():
        raise ProviderError("The model returned an empty response.")
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
        candidate = re.sub(r"\s*```$", "", candidate)
    src = candidate
    try:
        parsed = json.loads(src)
    except json.JSONDecodeError:
        start = src.find("{")
        end = src.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError("The model response was not valid JSON.") from None
        try:
            parsed = json.loads(src[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ProviderError(f"The model response was not valid JSON: {exc.msg}.") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("The model response was not a JSON object.")
    return parsed


class OllamaProvider(ModelProvider):
    name = "ollama"
    cloud = False

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float = 900.0,
        num_ctx: int = 8192,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.num_ctx = num_ctx

    def generate(self, request: LLMRequest) -> LLMResult:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "stream": False,
            "format": request.schema.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
            )
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Could not reach Ollama at {self.base_url}. Is `ollama serve` running and is model '{self.model}' pulled?"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderError(f"Ollama timed out after {self.timeout_seconds:g}s.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Ollama request failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            detail = response.text[:400].strip()
            raise ProviderError(f"Ollama returned HTTP {response.status_code}: {detail}")
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError("Ollama returned a non-JSON HTTP response.") from exc
        content = (body.get("message") or {}).get("content") or ""
        data = parse_json_object(content)
        return LLMResult(
            data=data,
            raw_text=content,
            provider=self.name,
            model=str(body.get("model") or self.model),
            latency_ms=latency_ms,
            prompt_tokens=body.get("prompt_eval_count"),
            completion_tokens=body.get("eval_count"),
            cloud=False,
        )


class ReplayProvider(ModelProvider):
    """Deterministic fixture replay for tests and golden evaluation only."""

    name = "replay"
    cloud = False

    def __init__(self, *, fixtures_dir, model: str = "deterministic-fixture-replay") -> None:
        self.fixtures_dir = fixtures_dir
        self.model = model

    def _load(self, pair_id: str | None) -> dict:
        if not pair_id:
            raise ProviderError(
                "Replay provider only works with fixture pairs. Load a sample pair or switch MODEL_PROVIDER to ollama/gemini."
            )
        path = self.fixtures_dir / "replay" / f"{pair_id}.json"
        if not path.exists():
            raise ProviderError(f"No replay extraction exists for '{pair_id}'. Load a sample pair or use a real model provider.")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Could not read replay data for '{pair_id}': {exc}") from exc

    def generate(self, request: LLMRequest) -> LLMResult:
        pair_id = request.context.get("pair_id")
        replay = self._load(pair_id)
        if request.purpose == "extract_document":
            role = request.context.get("role")
            if role not in ("invoice", "grn") or role not in replay:
                raise ProviderError(f"Replay data for '{pair_id}' has no extraction for role '{role}'.")
            data = replay[role]
        elif request.purpose == "investigate":
            index = str(request.context.get("invoice_index", 0))
            turn = int(request.context.get("turn", 0))
            decisions = (replay.get("agent") or {}).get(index) or []
            if turn < len(decisions):
                data = decisions[turn]
            else:
                data = {
                    "action": "needs_review",
                    "rationale": "Deterministic replay has no further scripted action for this ambiguous line.",
                }
        else:
            raise ProviderError(f"Replay provider does not support purpose '{request.purpose}'.")
        return LLMResult(
            data=data,
            raw_text=json.dumps(data, ensure_ascii=False),
            provider=self.name,
            model=self.model,
            latency_ms=0,
            prompt_tokens=0,
            completion_tokens=0,
            cloud=False,
        )
