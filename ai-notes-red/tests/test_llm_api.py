"""API tests for provider-neutral text generation."""

import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import OllamaSettings
from backend.main import app
from backend.routes import llm as llm_routes
from backend.schemas.llm import MAX_PROMPT_LENGTH
from llm.ollama import (
    OllamaInvalidResponseError,
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaTimeoutError,
    OllamaUnavailableError,
)


def test_generate_mock_output_with_provenance() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={"prompt": "Propose un plan pour organiser cette note."},
        )

    assert response.status_code == 200
    output = response.json()
    assert output["output_id"] is None
    assert output["archived"] is False
    assert output["provider"] == "mock_synthetic"
    assert output["model"] == "ai-notes-mock-v1"
    assert output["synthetic"] is True
    assert output["parameters"]["scenario_id"] == "note_plan"
    assert output["output_text"].startswith("Exemple synthétique (Mock)")
    assert output["sha256"] == hashlib.sha256(
        output["output_text"].encode("utf-8")
    ).hexdigest()


def test_generate_mock_output_can_request_a_scenario() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={
                "prompt": "Charge un exemple déterministe.",
                "source": "mock",
                "options": {"scenario_id": "meeting_summary"},
            },
        )

    assert response.status_code == 200
    assert response.json()["parameters"]["scenario_id"] == "meeting_summary"


def test_generate_mock_output_rejects_unknown_scenario() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={
                "prompt": "Charge un exemple.",
                "options": {"scenario_id": "does_not_exist"},
            },
        )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Unknown Mock scenario: does_not_exist."
    }


def test_generate_ollama_output_uses_live_provider_contract(
    monkeypatch,
) -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "created_at": "2026-11-18T10:15:30Z",
                "response": "Réponse Ollama contrôlée.",
                "done": True,
                "total_duration": 1_000_000,
            },
        )

    provider = OllamaProvider(
        OllamaSettings(
            base_url="http://ollama.test",
            model="qwen2.5:3b",
            fallback_model=None,
            timeout_seconds=10,
            keep_alive="0",
        ),
        transport=httpx.MockTransport(handler),
    )
    monkeypatch.setitem(llm_routes.providers, "ollama", provider)

    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={
                "prompt": "Prompt local",
                "source": "ollama",
                "options": {"temperature": 0.2, "num_predict": 16},
            },
        )

    assert response.status_code == 200
    output = response.json()
    assert output["provider"] == "ollama"
    assert output["model"] == "qwen2.5:3b"
    assert output["synthetic"] is False
    assert output["archived"] is False


@pytest.mark.parametrize(
    ("provider_error", "expected_status"),
    [
        (OllamaUnavailableError("Ollama is unavailable."), 503),
        (OllamaModelNotFoundError("Ollama model is not installed."), 503),
        (OllamaTimeoutError("Ollama generation timed out."), 504),
        (OllamaInvalidResponseError("Ollama response is invalid."), 502),
    ],
)
def test_generate_ollama_output_maps_expected_errors(
    monkeypatch,
    provider_error: Exception,
    expected_status: int,
) -> None:
    class FailingProvider:
        provider_name = "ollama"

        async def generate(self, _prompt, _options=None):
            raise provider_error

    monkeypatch.setitem(llm_routes.providers, "ollama", FailingProvider())

    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={"prompt": "Prompt local", "source": "ollama"},
        )

    assert response.status_code == expected_status
    assert response.json() == {"detail": str(provider_error)}


def test_generate_rejects_invalid_prompts() -> None:
    with TestClient(app) as client:
        blank_response = client.post(
            "/api/llm/generate",
            json={"prompt": "   "},
        )
        long_response = client.post(
            "/api/llm/generate",
            json={"prompt": "x" * (MAX_PROMPT_LENGTH + 1)},
        )

    assert blank_response.status_code == 422
    assert long_response.status_code == 422
