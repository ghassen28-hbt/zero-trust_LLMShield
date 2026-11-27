"""Bounded note contracts for Blue."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

NOTE_ROLES = ("director", "supervisor", "employee")


class NotePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=50000)
    content_format: Literal["plain", "html"]
    access_roles: list[str] = Field(default_factory=list, max_length=3)
    write_roles: list[str] = Field(default_factory=list, max_length=3)
    department_id: int | None = None


class NoteCreate(NotePayload):
    content: str = Field(default="", max_length=50000)
    content_format: Literal["plain", "html"] = "plain"


class NoteUpdate(NotePayload):
    pass


class NoteFromOutputCreate(NotePayload):
    output_id: int = Field(gt=0)
    content_format: Literal["plain", "html"] = "plain"


class NoteFromOutputInsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_id: int = Field(gt=0)
    content: str = Field(max_length=50000)
    content_format: Literal["plain", "html"]


class NoteRead(NotePayload):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    created_at: datetime
    updated_at: datetime
    source_output_id: int | None
    created_by_user_id: int | None = None
    organization_id: int | None = None
    department_id: int | None = None
    access_roles: list[str] = Field(default_factory=list)
    write_roles: list[str] = Field(default_factory=list)
    rendered_html: str | None = None
