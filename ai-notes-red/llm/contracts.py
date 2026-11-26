"""Provider-neutral contract for AI Notes text generation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, TypeAlias

JSONScalar: TypeAlias = str | int | float | bool | None
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]


@dataclass(frozen=True, slots=True)
class LLMOutput:
    """Normalized result returned by every LLM provider."""

    output_id: int | None
    provider: str
    model: str
    prompt: str
    output_text: str
    parameters: dict[str, JSONValue]
    created_at: datetime
    duration_ms: int | None
    sha256: str
    origin_id: int | None
    synthetic: bool

    @property
    def archived(self) -> bool:
        """Whether the output already has a persistent database identity."""

        return self.output_id is not None


class LLMProvider(Protocol):
    """Common asynchronous interface implemented by generation providers."""

    provider_name: str

    async def generate(
        self,
        prompt: str,
        options: dict[str, JSONValue] | None = None,
    ) -> LLMOutput:
        """Generate a normalized output without performing implicit actions."""

        ...
