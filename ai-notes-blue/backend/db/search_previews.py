"""Server-side persistence for AI-derived filter previews."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from backend.db.connection import open_database_connection
from backend.services.search_filter_integrity import filter_sha256


@dataclass(frozen=True, slots=True)
class SearchFilterPreviewRecord:
    id: UUID
    source_output_id: int
    source_output_sha256: str
    filter: dict[str, Any]
    filter_sha256: str
    created_at: datetime
    consumed_at: datetime | None


def create_search_filter_preview(
    *,
    source_output_id: int,
    source_output_sha256: str,
    filter_data: dict[str, Any],
    user_id: int,
) -> SearchFilterPreviewRecord:
    """Persist exactly the filter shown to the user before confirmation."""

    preview_id = uuid4()
    digest = filter_sha256(filter_data)
    with open_database_connection() as connection:
        row = connection.execute(
            """
            INSERT INTO ai_search_filter_previews (
                id,
                source_output_id,
                source_output_sha256,
                filter_json,
                filter_sha256,
                user_id
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, source_output_id, source_output_sha256,
                      filter_json, filter_sha256, created_at, consumed_at
            """,
            (
                preview_id,
                source_output_id,
                source_output_sha256,
                Jsonb(filter_data),
                digest,
                user_id,
            ),
        ).fetchone()

    if row is None:
        raise RuntimeError("PostgreSQL did not return the AI search preview.")
    raw_filter = row[3]
    return SearchFilterPreviewRecord(
        id=row[0],
        source_output_id=int(row[1]),
        source_output_sha256=str(row[2]),
        filter=raw_filter if isinstance(raw_filter, dict) else {},
        filter_sha256=str(row[4]),
        created_at=row[5],
        consumed_at=row[6],
    )
