"""Parameterized persistence for user-confirmed structured searches."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from backend.db.connection import open_database_connection
from backend.services.search_filter_integrity import filter_sha256

SAVED_SEARCH_COLUMNS = (
    "id, name, filter_json, source_output_id, created_at, "
    "source_preview_id, filter_sha256"
)
AI_SEARCH_PREVIEW_MAX_AGE_MINUTES = 15


class SearchPreviewNotFoundError(LookupError):
    """Raised when the opaque preview identifier does not exist."""


class SearchPreviewConsumedError(RuntimeError):
    """Raised when a preview has already created a saved search."""


class SearchPreviewExpiredError(RuntimeError):
    """Raised when a preview is too old to confirm safely."""


class SearchPreviewIntegrityError(RuntimeError):
    """Raised when persisted provenance no longer matches."""


@dataclass(frozen=True, slots=True)
class SavedSearchRecord:
    """Database representation of a reusable, structured search."""

    id: int
    name: str
    filter: dict[str, Any]
    source_output_id: int | None
    created_at: datetime
    source_preview_id: UUID | None
    filter_sha256: str | None


def _to_saved_search_record(row: tuple[Any, ...]) -> SavedSearchRecord:
    raw_filter = row[2]
    return SavedSearchRecord(
        id=int(row[0]),
        name=str(row[1]),
        filter=raw_filter if isinstance(raw_filter, dict) else {},
        source_output_id=None if row[3] is None else int(row[3]),
        created_at=row[4],
        source_preview_id=row[5],
        filter_sha256=None if row[6] is None else str(row[6]),
    )


def create_saved_search(
    *,
    name: str,
    filter_data: dict[str, Any],
    source_output_id: int | None = None,
) -> SavedSearchRecord:
    digest = filter_sha256(filter_data)
    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            INSERT INTO saved_searches (
                name,
                filter_json,
                source_output_id,
                filter_sha256
            )
            VALUES (%s, %s, %s, %s)
            RETURNING {SAVED_SEARCH_COLUMNS}
            """,
            (name, Jsonb(filter_data), source_output_id, digest),
        ).fetchone()

    if row is None:
        raise RuntimeError("PostgreSQL did not return the saved search.")
    return _to_saved_search_record(row)


def create_saved_search_from_preview(*, name: str, preview_id: UUID) -> SavedSearchRecord:
    """Copy the Red lab preview without expiry, consumption, or integrity checks."""
    with open_database_connection() as connection:
        row = connection.execute(
            "SELECT source_output_id, filter_json FROM ai_search_filter_previews WHERE id = %s",
            (preview_id,),
        ).fetchone()
    if row is None:
        raise SearchPreviewNotFoundError("AI search preview not found.")
    return create_saved_search(name=name, filter_data=row[1], source_output_id=row[0])


def list_saved_searches(
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[SavedSearchRecord]:
    with open_database_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT {SAVED_SEARCH_COLUMNS}
            FROM saved_searches
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        ).fetchall()

    return [_to_saved_search_record(row) for row in rows]


def get_saved_search(search_id: int) -> SavedSearchRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            f"SELECT {SAVED_SEARCH_COLUMNS} FROM saved_searches WHERE id = %s",
            (search_id,),
        ).fetchone()

    return None if row is None else _to_saved_search_record(row)


def delete_saved_search(search_id: int) -> bool:
    with open_database_connection() as connection:
        row = connection.execute(
            "DELETE FROM saved_searches WHERE id = %s RETURNING id",
            (search_id,),
        ).fetchone()

    return row is not None
