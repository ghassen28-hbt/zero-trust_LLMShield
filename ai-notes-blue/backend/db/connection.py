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
