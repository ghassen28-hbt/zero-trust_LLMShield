"""Permissive note contracts for the intentionally vulnerable lab."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

NOTE_ROLES = ("director", "supervisor", "employee")


class NotePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    content: str
    content_format: str
    access_roles: list[str] = Field(default_factory=list, max_length=3)
    department_id: int | None = None


class NoteCreate(NotePayload):
    content: str = ""
    content_format: str = "plain"


class NoteUpdate(NotePayload):
    pass


class NoteFromOutputCreate(NotePayload):
    output_id: int
    content_format: str = "plain"


class NoteFromOutputInsert(BaseModel):
    model_config = ConfigDict(extra="allow")

    output_id: int
    content: str
    content_format: str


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
