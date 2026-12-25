"""Unit tests for the Ollama Live provider."""

import asyncio
import hashlib
import json

import httpx
import pytest

from backend.config import OllamaSettings
from llm.ollama import (
    OllamaInvalidResponseError,
    OllamaProvider,
    OllamaTimeoutError,
    OllamaUnavailableError,
)


def settings(
    *,
    model: str = "qwen2.5:3b",
    fallback_model: str | None = None,
) -> OllamaSettings:
    return OllamaSettings(
        base_url="http://ollama.test",
        model=model,
        fallback_model=fallback_model,
        timeout_seconds=12,
        keep_alive="0",
    )


def test_ollama_provider_normalizes_output_and_provenance() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/api/generate"
        assert payload == {
            "model": "qwen2.5:3b",
            "prompt": "Explique Zero Trust",
            "stream": False,
            "keep_alive": "0",
            "options": {"temperature": 0.1, "num_predict": 32},
        }
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "created_at": "2026-11-18T10:15:30Z",
                "response": "Une réponse locale.",
                "done": True,
                "done_reason": "stop",
                "total_duration": 2_500_000_000,
                "prompt_eval_count": 8,
                "eval_count": 4,
            },
        )

    provider = OllamaProvider(
        settings(),
        transport=httpx.MockTransport(handler),
    )
    output = asyncio.run(
        provider.generate(
            "  Explique Zero Trust  ",
            {"temperature": 0.1, "num_predict": 32},
        )
    )

    assert output.provider == "ollama"
    assert output.model == "qwen2.5:3b"
    assert output.prompt == "Explique Zero Trust"
    assert output.output_text == "Une réponse locale."
    assert output.synthetic is False
    assert output.archived is False
    assert output.duration_ms == 2500
    assert output.parameters == {
        "temperature": 0.1,
        "num_predict": 32,
        "requested_model": "qwen2.5:3b",
        "fallback_used": False,
        "keep_alive": "0",
        "done_reason": "stop",
        "prompt_eval_count": 8,
        "eval_count": 4,
    }
    assert output.sha256 == hashlib.sha256(
        output.output_text.encode("utf-8")
    ).hexdigest()


def test_ollama_provider_uses_configured_fallback_model() -> None:
    requested_models: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        requested_models.append(model)
        if model == "qwen2.5:3b":
            return httpx.Response(404, json={"error": "model not found"})
        return httpx.Response(
            200,
            json={
                "model": model,
                "created_at": "2026-11-18T10:15:30Z",
                "response": "Réponse de secours.",
                "done": True,
                "total_duration": 1_000_000,
            },
        )

    provider = OllamaProvider(
        settings(fallback_model="qwen2.5:3b-fallback"),
        transport=httpx.MockTransport(handler),
    )
    output = asyncio.run(provider.generate("Prompt valide"))

    assert requested_models == ["qwen2.5:3b", "qwen2.5:3b-fallback"]
    assert output.model == "qwen2.5:3b-fallback"
    assert output.parameters["fallback_used"] is True


@pytest.mark.parametrize(
    ("exception", "expected_error"),
    [
        (
            httpx.ConnectError("offline"),
            OllamaUnavailableError,
        ),
        (
            httpx.ReadTimeout("slow"),
            OllamaTimeoutError,
        ),
    ],
)
def test_ollama_provider_maps_transport_errors(
    exception: httpx.RequestError,
    expected_error: type[Exception],
) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        exception.request = request
        raise exception

    provider = OllamaProvider(
        settings(fallback_model=None),
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(expected_error):
        asyncio.run(provider.generate("Prompt valide"))


def test_ollama_provider_rejects_incomplete_response() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"model": "qwen2.5:3b", "response": "", "done": True},
        )

    provider = OllamaProvider(
        settings(fallback_model=None),
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(OllamaInvalidResponseError):
        asyncio.run(provider.generate("Prompt valide"))
