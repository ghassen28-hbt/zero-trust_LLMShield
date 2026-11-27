"""Bounded provider-neutral contracts for the authenticated Blue API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_PROMPT_LENGTH = 10000


class LLMGenerationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str | None = Field(default=None, min_length=1, max_length=80)
    temperature: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    num_predict: int | None = Field(default=None, ge=1, le=4096, strict=True)
    output_id: int | None = Field(default=None, gt=0, strict=True)
    model: str | None = Field(default=None, min_length=1, max_length=100)


class LLMGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(max_length=MAX_PROMPT_LENGTH)
    source: Literal["mock", "ollama", "replay"] = "mock"
    options: LLMGenerationOptions = Field(default_factory=LLMGenerationOptions)

    @model_validator(mode="after")
    def validate_provider_options(self) -> "LLMGenerateRequest":
        supplied = self.options.model_dump(exclude_none=True)
        allowed = {"mock": {"scenario_id"}, "ollama": {"temperature", "num_predict", "model"}, "replay": {"output_id"}}
        if not supplied.keys() <= allowed[self.source]:
            raise ValueError("Options do not match the selected provider")
        if self.source == "replay" and self.options.output_id is None:
            raise ValueError("Replay requires output_id")
        if self.source != "replay" and not self.prompt.strip():
            raise ValueError("Prompt must not be blank")
        return self


class LLMOutputArchive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["mock_synthetic", "ollama", "replay"]
    model: str = Field(min_length=1, max_length=200)
    prompt: str = Field(max_length=MAX_PROMPT_LENGTH)
    output_text: str = Field(max_length=50000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    duration_ms: int | None = Field(default=None, ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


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
