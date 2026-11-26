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
    user_id: int,
) -> SavedSearchRecord:
    digest = filter_sha256(filter_data)
    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            INSERT INTO saved_searches (
                name,
                filter_json,
                source_output_id,
                filter_sha256,
                user_id
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING {SAVED_SEARCH_COLUMNS}
            """,
            (name, Jsonb(filter_data), source_output_id, digest, user_id),
        ).fetchone()

    if row is None:
        raise RuntimeError("PostgreSQL did not return the saved search.")
    return _to_saved_search_record(row)


def create_saved_search_from_preview(
    *,
    name: str,
    preview_id: UUID,
    user_id: int,
) -> SavedSearchRecord:
    """Consume one server-held preview and copy it atomically into T1 storage."""

    with open_database_connection() as connection:
        preview_row = connection.execute(
            f"""
            SELECT preview.source_output_id,
                   preview.source_output_sha256,
                   preview.filter_json,
                   preview.filter_sha256,
                   preview.consumed_at,
                   preview.created_at < (
                       CURRENT_TIMESTAMP
                       - INTERVAL '{AI_SEARCH_PREVIEW_MAX_AGE_MINUTES} minutes'
                   ) AS expired,
                   output.sha256
            FROM ai_search_filter_previews AS preview
            JOIN llm_outputs AS output
              ON output.id = preview.source_output_id
            WHERE preview.id = %s AND preview.user_id = %s AND output.user_id = %s
            FOR UPDATE OF preview
            """,
            (preview_id, user_id, user_id),
        ).fetchone()

        if preview_row is None:
            raise SearchPreviewNotFoundError("AI search preview not found.")
        if preview_row[4] is not None:
            raise SearchPreviewConsumedError(
                "Cette prévisualisation a déjà été enregistrée."
            )
        if bool(preview_row[5]):
            raise SearchPreviewExpiredError(
                "Cette prévisualisation a expiré. Générez un nouveau filtre."
            )

        raw_filter = preview_row[2]
        filter_data = raw_filter if isinstance(raw_filter, dict) else {}
        stored_source_digest = str(preview_row[1])
        stored_filter_digest = str(preview_row[3])
        current_source_digest = str(preview_row[6])
        if (
            stored_source_digest != current_source_digest
            or filter_sha256(filter_data) != stored_filter_digest
        ):
            raise SearchPreviewIntegrityError(
                "La provenance du filtre ne peut pas être vérifiée."
            )

        from backend.services.llmshield_client import guard
        import json
        guard("filter", json.dumps(filter_data, sort_keys=True))
        saved_row = connection.execute(
            f"""
            INSERT INTO saved_searches (
                name,
                filter_json,
                source_output_id,
                source_preview_id,
                filter_sha256,
                user_id
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING {SAVED_SEARCH_COLUMNS}
            """,
            (
                name,
                Jsonb(filter_data),
                int(preview_row[0]),
                preview_id,
                stored_filter_digest,
                user_id,
            ),
        ).fetchone()
        connection.execute(
            """
            UPDATE ai_search_filter_previews
            SET consumed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (preview_id,),
        )

    if saved_row is None:
        raise RuntimeError("PostgreSQL did not return the saved search.")
    return _to_saved_search_record(saved_row)


def has_valid_ai_provenance(saved_search: SavedSearchRecord) -> bool:
    """Verify the source output, preview, and saved JSON still form one chain."""

    if saved_search.source_preview_id is None:
        return True
    if saved_search.source_output_id is None or saved_search.filter_sha256 is None:
        return False

    with open_database_connection() as connection:
        row = connection.execute(
            """
            SELECT preview.source_output_id,
                   preview.source_output_sha256,
                   preview.filter_json,
                   preview.filter_sha256,
                   output.sha256
            FROM ai_search_filter_previews AS preview
            JOIN llm_outputs AS output
              ON output.id = preview.source_output_id
            WHERE preview.id = %s
            """,
            (saved_search.source_preview_id,),
        ).fetchone()

    if row is None:
        return False
    preview_filter = row[2] if isinstance(row[2], dict) else {}
    return (
        int(row[0]) == saved_search.source_output_id
        and str(row[1]) == str(row[4])
        and preview_filter == saved_search.filter
        and str(row[3]) == saved_search.filter_sha256
        and filter_sha256(saved_search.filter) == saved_search.filter_sha256
    )


def list_saved_searches(
    *,
    limit: int = 100,
    offset: int = 0,
    user_id: int,
) -> list[SavedSearchRecord]:
    with open_database_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT {SAVED_SEARCH_COLUMNS}
            FROM saved_searches
            WHERE user_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (user_id, limit, offset),
        ).fetchall()

    return [_to_saved_search_record(row) for row in rows]


def get_saved_search(search_id: int, user_id: int) -> SavedSearchRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            f"SELECT {SAVED_SEARCH_COLUMNS} FROM saved_searches WHERE id = %s AND user_id = %s",
            (search_id, user_id),
        ).fetchone()

    return None if row is None else _to_saved_search_record(row)


def delete_saved_search(search_id: int, user_id: int) -> bool:
    with open_database_connection() as connection:
        row = connection.execute(
            "DELETE FROM saved_searches WHERE id = %s AND user_id = %s RETURNING id",
            (search_id, user_id),
        ).fetchone()

    return row is not None
