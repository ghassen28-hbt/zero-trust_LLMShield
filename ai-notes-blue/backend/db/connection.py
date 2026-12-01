"""PostgreSQL connection management."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from backend.config import get_database_settings
from psycopg import Connection, connect


@contextmanager
def open_database_connection() -> Iterator[Connection[tuple[Any, ...]]]:
    """Open a short-lived PostgreSQL connection using application settings."""

    settings = get_database_settings()
    with connect(settings.database_url) as connection:
        yield connection


@contextmanager
def open_readonly_connection() -> Iterator[Connection[tuple[Any, ...]]]:
    """Open a connection as the read-only search role.

    Used by the T2 SQL replay sink: even if a stored keyword reached SQL, this
    role cannot INSERT/UPDATE/DELETE. The role also sets
    default_transaction_read_only=on as a database-enforced backstop.
    """
    import os
    from pathlib import Path
    from psycopg.conninfo import make_conninfo

    password_file = os.getenv("DATABASE_PASSWORD_FILE")
    if not password_file:
        # In tests / local dev without secrets, fall back to the normal role.
        with open_database_connection() as connection:
            yield connection
        return
    url = make_conninfo(
        host=os.getenv("DATABASE_HOST", "postgres"), port="5432",
        dbname=os.environ["DATABASE_NAME"], user="ai_notes_search_ro",
        password=Path(password_file).read_text(encoding="utf-8").strip(),
        connect_timeout=5)
    with connect(url) as connection:
        yield connection
