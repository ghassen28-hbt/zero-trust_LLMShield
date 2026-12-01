"""Parameterized PostgreSQL queries for notes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.db.connection import open_database_connection, open_readonly_connection

NOTE_COLUMNS = (
    "id, title, content, content_format, created_at, updated_at, source_output_id, "
    "created_by_user_id, organization_id, department_id"
)


@dataclass(frozen=True, slots=True)
class NoteRecord:
    """Database representation of a note."""

    id: int
    title: str
    content: str
    content_format: str
    created_at: datetime
    updated_at: datetime
    source_output_id: int | None
    created_by_user_id: int | None
    organization_id: int | None
    department_id: int | None


def _to_note_record(row: tuple[Any, ...]) -> NoteRecord:
    return NoteRecord(
        id=int(row[0]),
        title=str(row[1]),
        content=str(row[2]),
        content_format=str(row[3]),
        created_at=row[4],
        updated_at=row[5],
        source_output_id=None if row[6] is None else int(row[6]),
        created_by_user_id=None if row[7] is None else int(row[7]),
        organization_id=None if row[8] is None else int(row[8]),
        department_id=None if row[9] is None else int(row[9]),
    )


def create_note(
    *,
    title: str,
    content: str,
    content_format: str,
    source_output_id: int | None = None,
    created_by_user_id: int,
    organization_id: int,
    department_id: int | None = None,
    access_roles: tuple[str, ...] = (),
    write_roles: tuple[str, ...] = (),
) -> NoteRecord:
    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            INSERT INTO notes (
                title, content, content_format, source_output_id,
                created_by_user_id, organization_id, department_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING {NOTE_COLUMNS}
            """,
            (title, content, content_format, source_output_id, created_by_user_id,
             organization_id, department_id),
        ).fetchone()
        if row is not None and access_roles:
            write_set = set(write_roles)
            with connection.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO note_access_roles (note_id, role, permission) VALUES (%s, %s, %s)",
                    [(int(row[0]), role, "write" if role in write_set else "read") for role in access_roles],
                )

    if row is None:
        raise RuntimeError("PostgreSQL did not return the created note.")
    return _to_note_record(row)


def create_note_from_output(
    *,
    output_id: int,
    title: str,
    content: str,
    content_format: str,
    created_by_user_id: int,
    organization_id: int,
    department_id: int | None = None,
    access_roles: tuple[str, ...] = (),
    write_roles: tuple[str, ...] = (),
) -> NoteRecord | None:
    """Create an edited draft only when its archived source still exists."""

    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            INSERT INTO notes (
                title, content, content_format, source_output_id,
                created_by_user_id, organization_id, department_id
            )
            SELECT %s, %s, %s, id, %s, %s, %s
            FROM llm_outputs
            WHERE id = %s
            RETURNING {NOTE_COLUMNS}
            """,
            (title, content, content_format, created_by_user_id, organization_id, department_id, output_id),
        ).fetchone()
        if row is not None and access_roles:
            write_set = set(write_roles)
            with connection.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO note_access_roles (note_id, role, permission) VALUES (%s, %s, %s)",
                    [(int(row[0]), role, "write" if role in write_set else "read") for role in access_roles],
                )

    return None if row is None else _to_note_record(row)


def list_notes(
    *,
    query: str | None = None,
    search_content: bool = True,
    limit: int = 100,
    offset: int = 0,
    user_id: int,
    organization_id: int,
    role: str,
    department_id: int | None,
) -> list[NoteRecord]:
    conditions = ["notes.organization_id = %s", "(""notes.created_by_user_id = %s OR (notes.department_id IS NULL OR notes.department_id = %s) AND EXISTS (SELECT 1 FROM note_access_roles nar WHERE nar.note_id = notes.id AND nar.role = %s))"]
    parameters: list[Any] = [organization_id, user_id, department_id, role]

    if query:
        title_condition = "POSITION(LOWER(%s) IN LOWER(title)) > 0"
        conditions.append(title_condition)
        parameters.append(query)
        if search_content:
            content_condition = "POSITION(LOWER(%s) IN LOWER(content)) > 0"
            conditions[-1] = f"({title_condition} OR {content_condition})"
            parameters.append(query)

    sql = f"SELECT {NOTE_COLUMNS} FROM notes WHERE {' AND '.join(conditions)}"
    sql = f"{sql} ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s"
    parameters.extend((limit, offset))

    with open_database_connection() as connection:
        rows = connection.execute(sql, parameters).fetchall()

    return [_to_note_record(row) for row in rows]


def search_notes(
    *,
    keyword: str,
    scope: str,
    sort_order: str,
    limit: int,
    user_id: int,
    organization_id: int,
    role: str,
    department_id: int | None,
) -> tuple[list[NoteRecord], int]:
    """Run a structured search using only server-approved SQL fragments."""

    scope_conditions = {
        "title": "POSITION(LOWER(%s) IN LOWER(title)) > 0",
        "content": "POSITION(LOWER(%s) IN LOWER(content)) > 0",
        "all": (
            "(POSITION(LOWER(%s) IN LOWER(title)) > 0 "
            "OR POSITION(LOWER(%s) IN LOWER(content)) > 0)"
        ),
    }
    sort_clauses = {
        "updated_desc": "updated_at DESC, id DESC",
        "updated_asc": "updated_at ASC, id ASC",
        "title_asc": "LOWER(title) ASC, id ASC",
        "title_desc": "LOWER(title) DESC, id DESC",
    }

    try:
        condition = scope_conditions[scope]
        order_by = sort_clauses[sort_order]
    except KeyError as exc:
        raise ValueError("Unsupported structured search filter.") from exc

    parameters: tuple[str, ...] = (
        (keyword, keyword) if scope == "all" else (keyword,)
    )
    access_sql = "notes.organization_id = %s AND (notes.created_by_user_id = %s OR ((notes.department_id IS NULL OR notes.department_id = %s) AND EXISTS (SELECT 1 FROM note_access_roles nar WHERE nar.note_id = notes.id AND nar.role = %s)))"
    access_parameters = (organization_id, user_id, department_id, role)
    # T2 replay uses the read-only role: the SQL sink cannot write even if a
    # stored keyword somehow reached SQL unparameterized.
    with open_readonly_connection() as connection:
        count_row = connection.execute(
            f"SELECT COUNT(*) FROM notes WHERE {access_sql} AND {condition}",
            (*access_parameters, *parameters),
        ).fetchone()
        rows = connection.execute(
            f"""
            SELECT {NOTE_COLUMNS}
            FROM notes
            WHERE {access_sql} AND {condition}
            ORDER BY {order_by}
            LIMIT %s
            """,
            (*access_parameters, *parameters, limit),
        ).fetchall()

    if count_row is None:
        raise RuntimeError("PostgreSQL did not return the search result count.")
    return [_to_note_record(row) for row in rows], int(count_row[0])


def count_notes() -> int:
    with open_database_connection() as connection:
        row = connection.execute("SELECT COUNT(*) FROM notes").fetchone()

    if row is None:
        raise RuntimeError("PostgreSQL did not return the notes count.")
    return int(row[0])


def get_note(note_id: int) -> NoteRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            f"SELECT {NOTE_COLUMNS} FROM notes WHERE id = %s",
            (note_id,),
        ).fetchone()

    return None if row is None else _to_note_record(row)


def update_note(
    note_id: int,
    *,
    title: str,
    content: str,
    content_format: str,
    access_roles: tuple[str, ...] | None = None,
    write_roles: tuple[str, ...] | None = None,
) -> NoteRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            UPDATE notes
            SET title = %s, content = %s, content_format = %s
            WHERE id = %s
            RETURNING {NOTE_COLUMNS}
            """,
            (title, content, content_format, note_id),
        ).fetchone()
        if row is not None and access_roles is not None:
            write_set = set(write_roles) if write_roles is not None else set()
            connection.execute("DELETE FROM note_access_roles WHERE note_id = %s", (note_id,))
            if access_roles:
                with connection.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO note_access_roles (note_id, role, permission) VALUES (%s, %s, %s)",
                        [(note_id, role, "write" if role in write_set else "read") for role in access_roles],
                    )

    return None if row is None else _to_note_record(row)


def get_access_roles(note_id: int) -> tuple[str, ...]:
    with open_database_connection() as connection:
        rows = connection.execute(
            "SELECT role FROM note_access_roles WHERE note_id = %s", (note_id,)
        ).fetchall()
    return tuple(row[0] for row in rows)


def get_write_roles(note_id: int) -> tuple[str, ...]:
    with open_database_connection() as connection:
        rows = connection.execute(
            "SELECT role FROM note_access_roles WHERE note_id = %s AND permission = 'write'", (note_id,)
        ).fetchall()
    return tuple(row[0] for row in rows)


def update_note_from_output(
    note_id: int,
    *,
    output_id: int,
    content: str,
    content_format: str,
) -> NoteRecord | None:
    """Save a confirmed combined draft and retain its latest AI provenance."""

    with open_database_connection() as connection:
        row = connection.execute(
            f"""
            UPDATE notes
            SET content = %s, content_format = %s, source_output_id = %s
            WHERE id = %s
              AND EXISTS (SELECT 1 FROM llm_outputs WHERE id = %s)
            RETURNING {NOTE_COLUMNS}
            """,
            (content, content_format, output_id, note_id, output_id),
        ).fetchone()

    return None if row is None else _to_note_record(row)


def delete_note(note_id: int) -> bool:
    with open_database_connection() as connection:
        row = connection.execute(
            "DELETE FROM notes WHERE id = %s RETURNING id",
            (note_id,),
        ).fetchone()

    return row is not None
