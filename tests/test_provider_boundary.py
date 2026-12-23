from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from grn_checker.config import Settings
from grn_checker.llm import ExtractionFailed, ModelCallError, ModelGateway
from grn_checker.providers import (
    GeminiProvider,
    LLMRequest,
    LLMResult,
    ModelProvider,
    OllamaProvider,
    ProviderError,
    ReplayProvider,
    build_fallback_provider,
    build_primary_provider,
    make_provider,
)
from grn_checker.providers.gemini import gemini_schema
from grn_checker.providers.ollama import parse_json_object
from grn_checker.schemas import AgentDecision, DocumentExtraction


# --------------------------------------------------------------------------- helpers
class FakeResponse:
    def __init__(self, status_code: int = 200, body: Any = None, text: str = "", bad_json: bool = False):
        self.status_code = status_code
        self._body = body
        self.text = text
        self._bad_json = bad_json

    def json(self) -> Any:
        if self._bad_json:
            raise ValueError("not json")
        return self._body


class ScriptedProvider(ModelProvider):
    def __init__(
        self,
        name: str,
        model: str,
        outputs: list[Any],
        *,
        cloud: bool = False,
    ) -> None:
        self.name = name
        self.model = model
        self.cloud = cloud
        self.outputs = list(outputs)
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResult:
        self.requests.append(request)
        if not self.outputs:
            raise ProviderError("script exhausted")
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        data = item if isinstance(item, dict) else item.data
        return LLMResult(
            data=data,
            raw_text=json.dumps(data),
            provider=self.name,
            model=self.model,
            latency_ms=7,
            prompt_tokens=11,
            completion_tokens=5,
            cloud=self.cloud,
        )


def _extraction_data() -> dict[str, Any]:
    return {
        "document_role": "invoice",
        "document_number": "INV-1",
        "supplier_name": "Supplier",
        "items": [
            {
                "product_name": "Widget Pro",
                "quantity": 4,
                "unit": "pcs",
                "source_page": 1,
                "source_quote": "Widget Pro 4 pcs",
            }
        ],
    }


def _request(purpose: str = "extract_document") -> LLMRequest:
    return LLMRequest(
        system="sys",
        user="usr",
        schema=DocumentExtraction,
        purpose=purpose,
        context={"pair_id": "pair_x"},
    )


def _gateway(settings: Settings, events: list[tuple[str, str, str, dict]]) -> ModelGateway:
    gateway = ModelGateway(settings, lambda stage, kind, message, data: events.append((stage, kind, message, data)))
    # Never touch real providers in these tests.
    gateway.primary = ScriptedProvider("primary", "primary-model", [])
    gateway.fallback = None
    return gateway


# ------------------------------------------------------------------------- parse JSON
def test_parse_json_object_plain_and_fenced_and_embedded() -> None:
    assert parse_json_object('{"action": "needs_review"}') == {"action": "needs_review"}
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('```\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_object('Here you go: {"a": {"b": 3}} hope that helps') == {"a": {"b": 3}}


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("", "empty response"),
        ("   ", "empty response"),
        ("not json at all", "not valid JSON"),
        ("[1, 2, 3]", "not a JSON object"),
        ('"just a string"', "not a JSON object"),
        ("{broken json", "not valid JSON"),
    ],
)
def test_parse_json_object_rejects_unusable_text(text: str, needle: str) -> None:
    with pytest.raises(ProviderError) as exc:
        parse_json_object(text)
    assert needle.lower() in str(exc.value).lower()


# ------------------------------------------------------------------------- factory
def test_make_provider_builds_each_configured_provider(tmp_path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    ollama = make_provider(
        "ollama",
        Settings(
            model_provider="ollama",
            ollama_base_url="http://127.0.0.1:9999/",
            ollama_model="qwen-test",
            ollama_timeout_seconds=12.5,
            ollama_num_ctx=4096,
        ),
    )
    assert isinstance(ollama, OllamaProvider)
    assert ollama.base_url == "http://127.0.0.1:9999"
    assert ollama.model == "qwen-test" and ollama.timeout_seconds == 12.5 and ollama.num_ctx == 4096
    assert ollama.name == "ollama" and ollama.cloud is False

    gemini = make_provider(
        "gemini",
        Settings(
            model_provider="gemini",
            gemini_api_key="key-123",
            gemini_model="gemini-test",
            gemini_timeout_seconds=33.0,
        ),
    )
    assert isinstance(gemini, GeminiProvider)
    assert gemini.api_key == "key-123" and gemini.model == "gemini-test"
    assert gemini.timeout_seconds == 33.0
    assert gemini.name == "gemini" and gemini.cloud is True

    replay = make_provider("replay", Settings(model_provider="replay", fixtures_dir=fixtures))
    assert isinstance(replay, ReplayProvider)
    assert replay.fixtures_dir == fixtures and replay.name == "replay" and replay.cloud is False

    with pytest.raises(ProviderError) as exc:
        make_provider("mystery", Settings(model_provider="replay", fixtures_dir=fixtures))
    assert "Unknown model provider 'mystery'" in str(exc.value)


def test_build_primary_and_fallback_provider_policy(tmp_path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    base = Settings(model_provider="ollama", fixtures_dir=fixtures, gemini_api_key=None)
    assert isinstance(build_primary_provider(base), OllamaProvider)
    assert build_fallback_provider(base) is None  # disabled by default

    enabled_no_key = base.model_copy(update={"cloud_fallback_enabled": True, "gemini_api_key": None})
    assert build_fallback_provider(enabled_no_key) is None

    enabled = base.model_copy(update={"cloud_fallback_enabled": True, "gemini_api_key": "g-key"})
    fallback = build_fallback_provider(enabled)
    assert isinstance(fallback, GeminiProvider) and fallback.cloud is True
    assert fallback.api_key == "g-key" and fallback.model == "gemini-3.5-flash-lite"

    gemini_primary = enabled.model_copy(update={"model_provider": "gemini"})
    assert build_fallback_provider(gemini_primary) is None
    replay_primary = enabled.model_copy(update={"model_provider": "replay"})
    assert build_fallback_provider(replay_primary) is None


# ------------------------------------------------------------------------- ollama
def test_ollama_provider_posts_expected_payload_and_parses_result(monkeypatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, *, json: dict, timeout: Any) -> FakeResponse:
        seen["url"] = url
        seen["json"] = json
        seen["timeout"] = timeout
        return FakeResponse(
            body={
                "model": "qwen2.5:3b",
                "message": {"content": '```json\n{"document_role": "invoice", "items": []}\n```'},
                "prompt_eval_count": 42,
                "eval_count": 17,
            }
        )

    monkeypatch.setattr("grn_checker.providers.ollama.httpx.post", fake_post)
    provider = OllamaProvider(base_url="http://localhost:11434/", model="qwen2.5:3b", timeout_seconds=30, num_ctx=2048)
    request = LLMRequest(
        system="system prompt",
        user="user prompt",
        schema=AgentDecision,
        purpose="investigate",
        context={},
    )
    result = provider.generate(request)
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["json"]["model"] == "qwen2.5:3b"
    assert seen["json"]["stream"] is False
    assert seen["json"]["options"] == {"temperature": 0, "num_ctx": 2048}
    assert seen["json"]["format"] == AgentDecision.model_json_schema()
    assert seen["json"]["messages"] == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user prompt"},
    ]
    assert result.data == {"document_role": "invoice", "items": []}
    assert result.provider == "ollama" and result.model == "qwen2.5:3b"
    assert result.prompt_tokens == 42 and result.completion_tokens == 17 and result.cloud is False
    assert result.latency_ms >= 0


def test_ollama_provider_falls_back_to_configured_model_name(monkeypatch) -> None:
    monkeypatch.setattr(
        "grn_checker.providers.ollama.httpx.post",
        lambda *a, **k: FakeResponse(body={"message": {"content": '{"ok": true}'}}),
    )
    provider = OllamaProvider(base_url="http://localhost:11434", model="my-model")
    result = provider.generate(_request())
    assert result.model == "my-model"
    assert provider.timeout_seconds == 900.0
    assert result.prompt_tokens is None and result.completion_tokens is None


def test_ollama_provider_error_paths(monkeypatch) -> None:
    provider = OllamaProvider(base_url="http://localhost:11434", model="m")

    def raise_exc(exc: Exception):
        def _fake(*args, **kwargs):
            raise exc

        return _fake

    monkeypatch.setattr(
        "grn_checker.providers.ollama.httpx.post",
        raise_exc(httpx.ConnectError("refused")),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "Could not reach Ollama" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.ollama.httpx.post",
        raise_exc(httpx.ReadTimeout("slow")),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "timed out" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.ollama.httpx.post",
        lambda *a, **k: FakeResponse(status_code=404, text="model 'm' not found"),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "HTTP 404" in str(exc.value) and "not found" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.ollama.httpx.post",
        lambda *a, **k: FakeResponse(bad_json=True),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "non-JSON HTTP response" in str(exc.value)


# ------------------------------------------------------------------------- gemini
def test_gemini_schema_converts_nullable_refs_and_literals() -> None:
    agent = gemini_schema(AgentDecision.model_json_schema())
    assert agent["type"] == "object"
    assert agent["required"] == ["action"]
    assert agent["properties"]["action"]["enum"] == [
        "search_catalogue",
        "get_document_excerpt",
        "propose_match",
        "needs_review",
    ]
    confidence = agent["properties"]["confidence"]
    assert confidence["type"] == "number"
    assert confidence["nullable"] is True
    assert "anyOf" not in confidence

    extraction = gemini_schema(DocumentExtraction.model_json_schema())
    assert "$defs" not in extraction
    item_schema = extraction["properties"]["items"]["items"]
    assert item_schema["type"] == "object"
    assert "product_name" in item_schema["properties"]
    assert item_schema["properties"]["quantity"]["nullable"] is True
    assert extraction["properties"]["items"]["type"] == "array"


def test_gemini_provider_requires_key_and_sends_schema(monkeypatch) -> None:
    provider = GeminiProvider(api_key=None)
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "GEMINI_API_KEY is not configured" in str(exc.value)

    seen: dict[str, Any] = {}

    def fake_post(url: str, *, headers: dict, json: dict, timeout: Any) -> FakeResponse:
        seen["url"] = url
        seen["headers"] = headers
        seen["json"] = json
        seen["timeout"] = timeout
        return FakeResponse(
            body={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"text": '{"action": "needs_review", '},
                                {"text": '"rationale": "two candidates"}'},
                            ]
                        },
                    }
                ],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20},
            }
        )

    monkeypatch.setattr("grn_checker.providers.gemini.httpx.post", fake_post)
    provider = GeminiProvider(api_key="secret-key", model="gemini-2.5-flash", timeout_seconds=15)
    request = LLMRequest(system="agent sys", user="agent user", schema=AgentDecision, purpose="investigate")
    result = provider.generate(request)
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert seen["headers"]["x-goog-api-key"] == "secret-key"
    assert seen["json"]["systemInstruction"] == {"parts": [{"text": "agent sys"}]}
    assert seen["json"]["contents"] == [{"role": "user", "parts": [{"text": "agent user"}]}]
    assert seen["json"]["generationConfig"]["temperature"] == 0
    assert seen["json"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["json"]["generationConfig"]["responseSchema"]["type"] == "object"
    assert result.data == {"action": "needs_review", "rationale": "two candidates"}
    assert result.provider == "gemini" and result.model == "gemini-2.5-flash-001"
    assert result.cloud is True
    assert result.prompt_tokens == 100 and result.completion_tokens == 20


def test_gemini_provider_error_paths(monkeypatch) -> None:
    provider = GeminiProvider(api_key="k", model="m", timeout_seconds=9)

    def fake_post_with(exc: Exception):
        def _fake(*args, **kwargs):
            raise exc

        return _fake

    monkeypatch.setattr("grn_checker.providers.gemini.httpx.post", fake_post_with(httpx.ReadTimeout("slow")))
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "timed out" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(status_code=429, text="quota"),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "HTTP 429" in str(exc.value) and "quota" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(bad_json=True),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "non-JSON HTTP response" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(body={"promptFeedback": {"blockReason": "SAFETY"}}),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "no candidates" in str(exc.value) and "SAFETY" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(
            body={
                "candidates": [
                    {"finishReason": "SAFETY", "content": {"parts": [{"text": '{"a": 1}'}]}}
                ]
            }
        ),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "finishReason=SAFETY" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(
            body={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "   "}]}}]}
        ),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "empty response" in str(exc.value)

    monkeypatch.setattr(
        "grn_checker.providers.gemini.httpx.post",
        lambda *a, **k: FakeResponse(
            body={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}]}
        ),
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(_request())
    assert "not valid JSON" in str(exc.value)


# ------------------------------------------------------------------ gateway retry/fallback
def test_gateway_retries_once_for_schema_failure_and_records_usage(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    primary = ScriptedProvider(
        "primary",
        "primary-model",
        [{"document_role": "invoice", "items": [{"quantity": "not-a-number"}]}, _extraction_data()],
    )
    gateway.primary = primary
    extraction, result = gateway.extract_document("invoice", ["page text"], {"ping": "x"})
    assert extraction.items[0].product_name == "Widget Pro"
    assert result.provider == "primary" and result.model == "primary-model"
    assert len(primary.requests) == 2
    assert "previous response failed validation" not in primary.requests[0].user
    assert "Your previous response failed validation" in primary.requests[1].user
    assert primary.requests[0].context == {"ping": "x", "role": "invoice", "attempt": 1}
    assert primary.requests[1].context == {"ping": "x", "role": "invoice", "attempt": 2}

    kinds = [kind for stage, kind, _, _ in events if stage == "Extract"]
    assert kinds == ["model_call", "model_error", "model_call", "model_result"]
    calls = [data for _, kind, _, data in events if kind == "model_call"]
    assert [call["attempt"] for call in calls] == [1, 2]
    assert calls[0]["prompt_version"] == "extract-v3"
    assert calls[0]["purpose"] == "extract_document"
    assert calls[0]["context"] == {"ping": "x", "role": "invoice"}
    assert calls[0]["provider"] == "primary" and calls[0]["cloud"] is False
    errors = [data for _, kind, _, data in events if kind == "model_error"]
    assert errors[0]["validation_errors"]
    assert errors[0]["raw_text"]
    result_event = next(data for _, kind, _, data in events if kind == "model_result")
    assert result_event["attempt"] == 2
    assert result_event["parsed"]["items"][0]["quantity"] == 4
    assert result_event["latency_ms"] == 7
    assert gateway.providers_used == ["primary"]
    assert gateway.models_used == ["primary-model"]
    assert gateway.cloud_used is False


def test_gateway_retryable_provider_error_retries_but_transport_error_does_not(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)

    retryable = ScriptedProvider(
        "primary",
        "pm",
        [ProviderError("The model returned an empty response."), _extraction_data()],
    )
    gateway.primary = retryable
    extraction, result = gateway.extract_document("invoice", ["page"])
    assert len(retryable.requests) == 2 and result.provider == "primary"
    assert len(extraction.items) == 1

    events.clear()
    non_retryable = ScriptedProvider("primary", "pm", [ProviderError("connection timed out")])
    gateway.primary = non_retryable
    with pytest.raises(ExtractionFailed) as exc:
        gateway.extract_document("invoice", ["page"])
    assert len(non_retryable.requests) == 1
    assert "INVOICE extraction failed" in str(exc.value)
    kinds = [kind for _, kind, _, _ in events]
    assert kinds == ["model_call", "model_error"]


def test_gateway_schema_failure_without_fallback_raises_extraction_failed(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    gateway.primary = ScriptedProvider("primary", "pm", [{"wrong": 1}, {"still": "wrong"}])
    with pytest.raises(ExtractionFailed) as exc:
        gateway.extract_document("grn", ["page"])
    assert "GRN extraction failed with primary" in str(exc.value)
    assert stats_calls(events) == 2
    assert not any(kind == "fallback_started" for _, kind, _, _ in events)


def stats_calls(events: list[tuple[str, str, str, dict]]) -> int:
    return sum(1 for _, kind, _, _ in events if kind == "model_call")


def test_gateway_extraction_fallback_is_visible_and_marks_cloud(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    gateway.primary = ScriptedProvider("ollama", "qwen-local", [ProviderError("schema mismatch"), ProviderError("schema mismatch")])
    gateway.fallback = ScriptedProvider("gemini", "gemini-2.5-flash", [_extraction_data()], cloud=True)
    extraction, result = gateway.extract_document("invoice", ["page"], {"pair_id": "pair_x"})
    assert len(extraction.items) == 1
    assert result.provider == "gemini" and result.model == "gemini-2.5-flash" and result.cloud is True
    kinds = [kind for _, kind, _, _ in events]
    assert kinds == ["model_call", "model_error", "model_call", "model_error", "fallback_started", "model_call", "model_result"]
    fallback_event = next(data for _, kind, _, data in events if kind == "fallback_started")
    assert fallback_event["from_provider"] == "ollama"
    assert fallback_event["to_provider"] == "gemini"
    assert fallback_event["to_model"] == "gemini-2.5-flash"
    assert fallback_event["cloud"] is True
    assert fallback_event["role"] == "invoice"
    assert "schema mismatch" in fallback_event["reason"]
    assert gateway.cloud_used is True
    # Only successful calls are recorded as providers/models used; failed primary attempts
    # remain visible through the model_call / model_error events.
    assert gateway.providers_used == ["gemini"]
    assert gateway.models_used == ["gemini-2.5-flash"]


def test_gateway_when_both_primary_and_fallback_fail(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    gateway.primary = ScriptedProvider("ollama", "qwen-local", [ProviderError("connection refused")])
    gateway.fallback = ScriptedProvider("gemini", "gemini-2.5-flash", [ProviderError("HTTP 429 quota")], cloud=True)
    with pytest.raises(ExtractionFailed) as exc:
        gateway.extract_document("grn", ["page"])
    message = str(exc.value)
    assert "GRN extraction failed with ollama" in message and "connection refused" in message
    assert "and gemini" in message and "HTTP 429 quota" in message
    # Primary transport error is not retried; fallback transport error is not retried either.
    assert sum(1 for _, kind, _, _ in events if kind == "model_call") == 2
    assert sum(1 for _, kind, _, _ in events if kind == "fallback_started") == 1


def test_gateway_unexpected_provider_exception_becomes_model_call_error(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    gateway.primary = ScriptedProvider("ollama", "pm", [RuntimeError("bug in provider")])
    with pytest.raises(ModelCallError) as exc:
        gateway.call_with_retry(gateway.primary, _request(), "Extract")
    assert "ollama provider error: bug in provider" in str(exc.value)
    error_event = next(data for _, kind, _, data in events if kind == "model_error")
    assert "provider error" in error_event["error"]
    assert len(gateway.primary.requests) == 1


def test_gateway_investigation_error_does_not_use_extraction_fallback(tmp_path, fixtures_dir) -> None:
    settings = Settings(model_provider="replay", fixtures_dir=fixtures_dir, data_dir=tmp_path / "data")
    events: list[tuple[str, str, str, dict]] = []
    gateway = _gateway(settings, events)
    gateway.primary = ScriptedProvider("ollama", "pm", [ProviderError("no usable answer")])
    gateway.fallback = ScriptedProvider("gemini", "gm", [{"action": "needs_review"}], cloud=True)
    request = LLMRequest(system="s", user="u", schema=AgentDecision, purpose="investigate", context={"pair_id": "p"})
    with pytest.raises(ModelCallError):
        gateway.call_with_retry(gateway.primary, request, "Investigate")
    assert len(gateway.fallback.requests) == 0
    calls = [data for _, kind, _, data in events if kind == "model_call"]
    assert calls[0]["prompt_version"] is None
    assert calls[0]["purpose"] == "investigate"
    # "no usable answer" is retryable for schema-style failures.
    assert len(calls) == 2


def test_replay_provider_requires_pair_and_purpose(fixtures_dir) -> None:
    provider = ReplayProvider(fixtures_dir=fixtures_dir)
    request = LLMRequest(
        system="s", user="u", schema=DocumentExtraction, purpose="extract_document", context={}
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(request)
    assert "only works with fixture pairs" in str(exc.value)

    missing = LLMRequest(
        system="s",
        user="u",
        schema=DocumentExtraction,
        purpose="extract_document",
        context={"pair_id": "no_such_pair", "role": "invoice"},
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(missing)
    assert "No replay extraction exists" in str(exc.value)

    wrong_purpose = LLMRequest(
        system="s", user="u", schema=AgentDecision, purpose="other", context={"pair_id": "pair_01_exact"}
    )
    with pytest.raises(ProviderError) as exc:
        provider.generate(wrong_purpose)
    assert "does not support purpose" in str(exc.value)


def test_replay_provider_returns_fixture_extractions_and_agent_decisions(fixtures_dir) -> None:
    provider = ReplayProvider(fixtures_dir=fixtures_dir)
    inv = provider.generate(
        LLMRequest(
            system="s",
            user="u",
            schema=DocumentExtraction,
            purpose="extract_document",
            context={"pair_id": "pair_04_pack_conversion", "role": "invoice"},
        )
    )
    assert inv.provider == "replay" and inv.cloud is False and inv.latency_ms == 0
    validated = DocumentExtraction.model_validate(inv.data)
    assert len(validated.items) == 6
    assert validated.items[1].product_name == "Sony Alpha ZV-E10 Mirrorless Kit 16-50"

    turn0 = provider.generate(
        LLMRequest(
            system="s",
            user="u",
            schema=AgentDecision,
            purpose="investigate",
            context={"pair_id": "pair_04_pack_conversion", "invoice_index": 2, "turn": 0},
        )
    )
    assert turn0.data["action"] == "search_catalogue"
    turn1 = provider.generate(
        LLMRequest(
            system="s",
            user="u",
            schema=AgentDecision,
            purpose="investigate",
            context={"pair_id": "pair_04_pack_conversion", "invoice_index": 2, "turn": 1},
        )
    )
    assert turn1.data["action"] == "propose_match"
    assert turn1.data["pack_fact_id"] == "pack-sony-zve10-carton"

    exhausted = provider.generate(
        LLMRequest(
            system="s",
            user="u",
            schema=AgentDecision,
            purpose="investigate",
            context={"pair_id": "pair_04_pack_conversion", "invoice_index": 2, "turn": 9},
        )
    )
    assert exhausted.data["action"] == "needs_review"
    assert "no further scripted action" in exhausted.data["rationale"]
