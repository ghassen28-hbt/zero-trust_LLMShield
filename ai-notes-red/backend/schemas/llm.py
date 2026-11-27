"""Permissive LLM contracts for the intentionally vulnerable lab."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class LLMGenerationOptions(BaseModel):
    model_config = ConfigDict(extra="allow")

    scenario_id: str | None = None
    temperature: float | None = None
    num_predict: int | None = None
    output_id: int | None = None
    model: str | None = None


class LLMGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    prompt: str
    source: str = "mock"
    options: LLMGenerationOptions = LLMGenerationOptions()


class LLMOutputArchive(BaseModel):
    model_config = ConfigDict(extra="allow")

    provider: str
    model: str
    prompt: str
    output_text: str
    parameters: dict[str, Any] = {}
    created_at: datetime
    duration_ms: int | None = None
    sha256: str


class LLMOutputRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="allow")

    output_id: int | None
    provider: str
    model: str
    prompt: str
    output_text: str
    parameters: dict[str, Any]
    created_at: datetime
    duration_ms: int | None
    sha256: str
    origin_id: int | None
    synthetic: bool
    archived: bool
