"""Ollama Live provider using the local HTTP API."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from time import perf_counter

import httpx

from backend.config import OllamaSettings, get_ollama_settings
from llm.contracts import JSONValue, LLMOutput


class OllamaProviderError(RuntimeError):
    """Base class for safe, expected Ollama failures."""


class OllamaUnavailableError(OllamaProviderError):
    """Raised when the Ollama process cannot be reached."""


class OllamaTimeoutError(OllamaProviderError):
    """Raised when generation exceeds the configured timeout."""


class OllamaModelNotFoundError(OllamaProviderError):
    """Raised when neither the primary nor fallback model is installed."""


class OllamaInvalidResponseError(OllamaProviderError):
    """Raised when Ollama returns an unusable response."""


def _response_created_at(raw_value: object) -> datetime:
    if not isinstance(raw_value, str):
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(UTC)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _duration_ms(raw_duration: object, elapsed_seconds: float) -> int:
    if isinstance(raw_duration, int) and raw_duration >= 0:
        return round(raw_duration / 1_000_000)
    return max(0, round(elapsed_seconds * 1000))


def _is_missing_model_response(response: httpx.Response) -> bool:
    if response.status_code != 404:
        return False
    try:
        detail = response.json().get("error", "")
    except (ValueError, AttributeError):
        return False
    return isinstance(detail, str) and "model" in detail.casefold()


class OllamaProvider:
    """Generate text with Ollama while preserving normalized provenance."""

    provider_name = "ollama"

    def __init__(
        self,
        settings: OllamaSettings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_ollama_settings()
        self._transport = transport

    async def generate(
        self,
        prompt: str,
        options: dict[str, JSONValue] | None = None,
    ) -> LLMOutput:
        """Send a bounded non-streaming generation request to Ollama."""

        normalized_prompt = prompt.strip()
        if not normalized_prompt:
            raise ValueError("Prompt must not be blank.")

        generation_options: dict[str, JSONValue] = {}
        for option_name in ("temperature", "num_predict", "model"):
            if option_name in (options or {}):
                generation_options[option_name] = (options or {})[option_name]
        json_mode = (options or {}).get("format") == "json"

        requested_model = generation_options.get("model")
        if requested_model is not None:
            if not isinstance(requested_model, str) or not requested_model:
                raise ValueError("Model selection must be a non-empty string.")
            if requested_model not in self.settings.allowed_models:
                raise OllamaModelNotFoundError(
                    f"Ollama model is not allowed: {requested_model}."
                )
            models = [requested_model]
        else:
            models = [self.settings.model]
            if (
                self.settings.fallback_model
                and self.settings.fallback_model != self.settings.model
            ):
                models.append(self.settings.fallback_model)

        started_at = perf_counter()
        missing_models: list[str] = []
        async with httpx.AsyncClient(
            base_url=self.settings.base_url,
            timeout=self.settings.timeout_seconds,
            transport=self._transport,
            trust_env=False,
        ) as client:
            for model_index, model in enumerate(models):
                payload: dict[str, object] = {
                    "model": model,
                    "prompt": normalized_prompt,
                    "stream": False,
                    "keep_alive": self.settings.keep_alive,
                }
                if json_mode:
                    payload["format"] = "json"
                request_options = {
                    key: value for key, value in generation_options.items()
                    if key != "model"
                }
                if request_options:
                    payload["options"] = request_options

                try:
                    response = await client.post("/api/generate", json=payload)
                except httpx.TimeoutException as exc:
                    raise OllamaTimeoutError(
                        f"Ollama generation timed out after "
                        f"{self.settings.timeout_seconds:g} seconds."
                    ) from exc
                except httpx.RequestError as exc:
                    raise OllamaUnavailableError(
                        "Ollama is unavailable. Start Ollama and retry."
                    ) from exc

                if _is_missing_model_response(response):
                    missing_models.append(model)
                    continue
                if response.status_code >= 500:
                    raise OllamaUnavailableError(
                        "Ollama is temporarily unavailable. Retry shortly."
                    )
                if response.status_code >= 400:
                    raise OllamaInvalidResponseError(
                        "Ollama rejected the generation request."
                    )

                try:
                    body = response.json()
                except ValueError as exc:
                    raise OllamaInvalidResponseError(
                        "Ollama returned invalid JSON."
                    ) from exc

                output_text = body.get("response") if isinstance(body, dict) else None
                if (
                    not isinstance(output_text, str)
                    or not output_text.strip()
                    or body.get("done") is not True
                ):
                    raise OllamaInvalidResponseError(
                        "Ollama returned an incomplete generation response."
                    )

                actual_model = body.get("model")
                if not isinstance(actual_model, str) or not actual_model:
                    actual_model = model

                parameters: dict[str, JSONValue] = {
                    **generation_options,
                    "requested_model": requested_model or self.settings.model,
                    "fallback_used": model_index > 0,
                    "keep_alive": self.settings.keep_alive,
                }
                for metric_name in (
                    "done_reason",
                    "prompt_eval_count",
                    "eval_count",
                ):
                    metric = body.get(metric_name)
                    if isinstance(metric, (str, int)) and not isinstance(metric, bool):
                        parameters[metric_name] = metric

                return LLMOutput(
                    output_id=None,
                    provider=self.provider_name,
                    model=actual_model,
                    prompt=normalized_prompt,
                    output_text=output_text,
                    parameters=parameters,
                    created_at=_response_created_at(body.get("created_at")),
                    duration_ms=_duration_ms(
                        body.get("total_duration"), perf_counter() - started_at
                    ),
                    sha256=hashlib.sha256(
                        output_text.encode("utf-8")
                    ).hexdigest(),
                    origin_id=None,
                    synthetic=False,
                )

        model_names = ", ".join(missing_models or models)
        raise OllamaModelNotFoundError(
            f"Ollama model is not installed: {model_names}."
        )
