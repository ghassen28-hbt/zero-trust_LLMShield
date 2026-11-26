"""Validation schemas for guarded link previews."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LinkPreviewRequest(BaseModel):
    """URL explicitly submitted for a server-side preview."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url", mode="before")
    @classmethod
    def normalize_url(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("url must not be blank")
            return normalized
        return value


class LinkPreviewRead(BaseModel):
    """Inert text representation of a public remote document."""

    model_config = ConfigDict(from_attributes=True)

    requested_url: str
    final_url: str
    domain: str
    title: str
    description: str | None
    excerpt: str | None
    site_name: str | None
    content_type: str
    status_code: int
    fetched_at: datetime
    truncated: bool
