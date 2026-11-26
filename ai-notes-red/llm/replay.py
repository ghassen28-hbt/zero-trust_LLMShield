"""Replay provider for exact reuse of an archived LLM output."""

from __future__ import annotations

from collections.abc import Callable

from backend.db import llm_outputs as output_repository
from llm.contracts import JSONValue, LLMOutput


class ReplayOutputNotFoundError(LookupError):
    """Raised when the selected archive no longer exists."""


class ReplayProvider:
    """Load an archived response without presenting it as a new generation."""

    provider_name = "replay"

    def __init__(
        self,
        output_loader: Callable[[int], output_repository.LLMOutputRecord | None]
        | None = None,
    ) -> None:
        self._output_loader = output_loader or output_repository.get_output

    async def generate(
        self,
        _prompt: str,
        options: dict[str, JSONValue] | None = None,
    ) -> LLMOutput:
        output_id = (options or {}).get("output_id")
        if not isinstance(output_id, int) or isinstance(output_id, bool):
            raise ValueError("Replay requires an archived output_id.")

        origin = self._output_loader(output_id)
        if origin is None:
            raise ReplayOutputNotFoundError("Archived LLM output not found.")

        return LLMOutput(
            output_id=None,
            provider=self.provider_name,
            model=origin.model,
            prompt=origin.prompt,
            output_text=origin.output_text,
            parameters={
                "replayed": True,
                "origin_provider": origin.provider,
                "origin_model": origin.model,
                "origin_created_at": origin.created_at.isoformat(),
                "origin_duration_ms": origin.duration_ms,
                "origin_parameters": origin.parameters,
            },
            created_at=origin.created_at,
            duration_ms=origin.duration_ms,
            sha256=origin.sha256,
            origin_id=origin.id,
            synthetic=origin.synthetic,
        )
