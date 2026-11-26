"""Integration tests for the PostgreSQL application connection."""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from backend.config import DatabaseConfigurationError, get_database_settings
from backend.db import llm_outputs as output_repository
from backend.db.connection import open_database_connection, read_database_identity
from backend.db.initialize import initialize_database
from psycopg.conninfo import conninfo_to_dict


@pytest.mark.integration
def test_database_connection_uses_restricted_application_role() -> None:
    try:
        settings = get_database_settings()
    except DatabaseConfigurationError:
        pytest.skip("DATABASE_URL is not configured")

    expected = conninfo_to_dict(settings.database_url)
    identity = read_database_identity()

    assert identity.user_name == expected["user"]
    assert identity.database_name == expected["dbname"]
    assert identity.is_superuser is False
    assert identity.can_create_database is False
    assert identity.can_create_role is False


@pytest.mark.integration
def test_schema_supports_persisted_notes() -> None:
    initialize_database(include_seed=False)
    initialize_database(include_seed=False)

    with open_database_connection() as connection:
        table_rows = connection.execute(
            """
            SELECT tablename
            FROM pg_catalog.pg_tables
            WHERE schemaname = 'public'
            """
        ).fetchall()

    table_names = {str(row[0]) for row in table_rows}
    assert {"notes", "llm_outputs", "saved_searches"} <= table_names

    test_title = f"AN-03 persistence test {uuid4()}"
    note_id: int | None = None

    try:
        with open_database_connection() as connection:
            inserted = connection.execute(
                """
                INSERT INTO notes (title, content)
                VALUES (%s, %s)
                RETURNING id
                """,
                (test_title, "Temporary integration-test note."),
            ).fetchone()

        assert inserted is not None
        note_id = int(inserted[0])

        with open_database_connection() as connection:
            persisted = connection.execute(
                "SELECT title, content_format FROM notes WHERE id = %s",
                (note_id,),
            ).fetchone()

        assert persisted == (test_title, "plain")
    finally:
        if note_id is not None:
            with open_database_connection() as connection:
                connection.execute("DELETE FROM notes WHERE id = %s", (note_id,))


@pytest.mark.integration
def test_schema_archives_and_reads_llm_output_provenance() -> None:
    initialize_database(include_seed=False)
    token = uuid4().hex
    output_text = f"Archived integration output {token}"
    output_id: int | None = None

    try:
        archived = output_repository.create_output(
            prompt=f"Prompt {token}",
            output_text=output_text,
            provider="mock_synthetic",
            model="ai-notes-mock-v1",
            parameters={"scenario_id": "integration", "synthetic": True},
            sha256=hashlib.sha256(output_text.encode("utf-8")).hexdigest(),
            created_at=datetime.now(UTC),
            duration_ms=7,
        )
        output_id = archived.id

        loaded = output_repository.get_output(output_id)
        listed = output_repository.list_outputs(limit=100)

        assert loaded == archived
        assert loaded.duration_ms == 7
        assert loaded.parameters["scenario_id"] == "integration"
        assert any(item.id == output_id for item in listed)
    finally:
        if output_id is not None:
            with open_database_connection() as connection:
                connection.execute(
                    "DELETE FROM llm_outputs WHERE id = %s",
                    (output_id,),
                )
