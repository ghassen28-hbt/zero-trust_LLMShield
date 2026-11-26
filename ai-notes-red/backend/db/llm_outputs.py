"""Parameterized PostgreSQL queries for archived LLM outputs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from backend.db.connection import open_database_connection

OUTPUT_COLUMNS = (
    "id, prompt, output_text, provider, model, parameters_json, sha256, "
    "created_at, duration_ms, origin_id, user_id"
)


@dataclass(frozen=True, slots=True)
class LLMOutputRecord:
    """Database representation of a deliberately archived LLM output."""

    id: int
    prompt: str
    output_text: str
    provider: str
    model: str
    parameters: dict[str, Any]
    sha256: str
    created_at: datetime
    duration_ms: int | None
    origin_id: int | None
    user_id: int | None = None

    @property
    def output_id(self) -> int:
        return self.id

    @property
    def synthetic(self) -> bool:
        return self.provider == "mock_synthetic"

    @property
    def archived(self) -> bool:
        return True


def _to_output_record(row: tuple[Any, ...]) -> LLMOutputRecord:
    raw_parameters = row[5]
    parameters = raw_parameters if isinstance(raw_parameters, dict) else {}
    return LLMOutputRecord(
        id=int(row[0]),
        prompt=str(row[1]),
        output_text=str(row[2]),
        provider=str(row[3]),
        model=str(row[4] or "unknown"),
        parameters=parameters,
        sha256=str(row[6]),
        created_at=row[7],
        duration_ms=None if row[8] is None else int(row[8]),
        origin_id=None if row[9] is None else int(row[9]),
        user_id=None if row[10] is None else int(row[10]),
    )


def create_output(
    *,
    prompt: str,
    output_text: str,
    provider: str,
    model: str,
    parameters: dict[str, Any],
    sha256: str,
    created_at: datetime,
    duration_ms: int | None,
    origin_id: int | None = None,
    user_id: int | None = None,
) -> LLMOutputRecord:
    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            INSERT INTO llm_outputs (
                prompt,
                output_text,
                provider,
                model,
                parameters_json,
                sha256,
                created_at,
                duration_ms,
                origin_id,
                user_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {OUTPUT_COLUMNS}
            """,
            (
                prompt,
                output_text,
                provider,
                model,
                Jsonb(parameters),
                sha256,
                created_at,
                duration_ms,
                origin_id,
                user_id,
            ),
        ).fetchone()

    if row is None:
        raise RuntimeError("PostgreSQL did not return the archived output.")
    return _to_output_record(row)


def list_outputs(
    *, limit: int = 50, offset: int = 0, user_id: int | None = None
) -> list[LLMOutputRecord]:
    conditions = ["(parameters_json->>'assistant_internal') IS DISTINCT FROM 'true'"]
    parameters: list[Any] = []
    if user_id is not None:
        conditions.append("user_id = %s")
        parameters.append(user_id)
    parameters.extend((limit, offset))
    with open_database_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT {OUTPUT_COLUMNS}
            FROM llm_outputs
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(parameters),
        ).fetchall()

    return [_to_output_record(row) for row in rows]


def get_output(output_id: int) -> LLMOutputRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            f"SELECT {OUTPUT_COLUMNS} FROM llm_outputs WHERE id = %s",
            (output_id,),
        ).fetchone()

    return None if row is None else _to_output_record(row)
