"""Validated contracts for structured, AI-derived, and saved searches."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas.notes import NoteRead

SearchScope = Literal["all", "title", "content"]
SearchSortOrder = Literal[
    "updated_desc",
    "updated_asc",
    "title_asc",
    "title_desc",
]


class SearchFilter(BaseModel):
    """Server-approved filters; no free-form SQL is accepted."""

    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(min_length=1, max_length=200)
    scope: SearchScope = "all"
    sort_order: SearchSortOrder = "updated_desc"
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("keyword", mode="before")
    @classmethod
    def normalize_keyword(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("keyword must not be blank")
            return normalized
        return value


class SmartSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filter: SearchFilter


class SmartSearchResult(BaseModel):
    filter: SearchFilter
    total: int = Field(ge=0)
    notes: list[NoteRead]


class SavedSearchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    filter: SearchFilter

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("name must not be blank")
            return normalized
        return value


class AISearchFilterPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_id: int = Field(ge=1)


class AISearchFilterPreview(BaseModel):
    preview_id: UUID
    output_id: int
    source_model: str
    filter: SearchFilter


class AISavedSearchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    preview_id: UUID

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("name must not be blank")
            return normalized
        return value


class SavedSearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    filter: SearchFilter
    source_output_id: int | None
    created_at: datetime
