"""Integration tests for the notes REST API."""

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.db import llm_outputs as output_repository
from backend.db import notes as note_repository
from backend.db.connection import open_database_connection
from backend.config import DatabaseConfigurationError, get_database_settings
from backend.db.initialize import initialize_database
from backend.main import app
from backend.schemas.notes import MAX_NOTE_CONTENT_LENGTH
from psycopg import OperationalError

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def initialized_database() -> None:
    try:
        get_database_settings()
    except DatabaseConfigurationError:
        pytest.skip("DATABASE_URL is not configured")
    initialize_database(include_seed=False)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_note_crud_lifecycle(client: TestClient) -> None:
    token = uuid4().hex
    note_id: int | None = None

    try:
        created_response = client.post(
            "/api/notes",
            json={"title": f"  CRUD {token}  "},
        )
        assert created_response.status_code == 201
        created = created_response.json()
        note_id = created["id"]
        assert created["title"] == f"CRUD {token}"
        assert created["content"] == ""
        assert created["content_format"] == "plain"

        listed_response = client.get("/api/notes", params={"q": token})
        assert listed_response.status_code == 200
        assert [note["id"] for note in listed_response.json()] == [note_id]

        read_response = client.get(f"/api/notes/{note_id}")
        assert read_response.status_code == 200
        assert read_response.json() == created

        updated_response = client.put(
            f"/api/notes/{note_id}",
            json={
                "title": f"Updated {token}",
                "content": "<strong>Safe API text</strong>",
                "content_format": "html",
            },
        )
        assert updated_response.status_code == 200
        updated = updated_response.json()
        assert updated["title"] == f"Updated {token}"
        assert updated["content_format"] == "html"
        assert updated["updated_at"] >= created["updated_at"]

        deleted_response = client.delete(f"/api/notes/{note_id}")
        assert deleted_response.status_code == 204
        assert deleted_response.content == b""
        note_id = None

        missing_response = client.get(f"/api/notes/{created['id']}")
        assert missing_response.status_code == 404
        assert missing_response.json() == {"detail": "Note not found."}
    finally:
        if note_id is not None:
            client.delete(f"/api/notes/{note_id}")


def test_search_can_include_or_exclude_note_content(client: TestClient) -> None:
    token = uuid4().hex
    note_ids: list[int] = []

    try:
        title_match = client.post(
            "/api/notes",
            json={"title": f"Title {token}", "content": "No match here."},
        )
        content_match = client.post(
            "/api/notes",
            json={"title": "Content-only search fixture", "content": token},
        )
        assert title_match.status_code == 201
        assert content_match.status_code == 201
        note_ids = [title_match.json()["id"], content_match.json()["id"]]

        title_only = client.get(
            "/api/notes",
            params={"q": token, "search_content": "false"},
        )
        assert title_only.status_code == 200
        assert {note["id"] for note in title_only.json()} == {note_ids[0]}

        title_and_content = client.get(
            "/api/notes",
            params={"q": token, "search_content": "true"},
        )
        assert title_and_content.status_code == 200
        assert {note["id"] for note in title_and_content.json()} == set(note_ids)
    finally:
        for note_id in note_ids:
            client.delete(f"/api/notes/{note_id}")


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "Invalid format", "content_format": "markdown"},
        {"title": "Too long", "content": "x" * (MAX_NOTE_CONTENT_LENGTH + 1)},
    ],
)
def test_create_note_rejects_invalid_payloads(
    client: TestClient, payload: dict[str, object]
) -> None:
    response = client.post("/api/notes", json=payload)
    assert response.status_code == 422


def test_missing_note_operations_return_404(client: TestClient) -> None:
    missing_id = 9_223_372_036_854_775_807
    update_response = client.put(
        f"/api/notes/{missing_id}",
        json={"title": "Missing", "content": "", "content_format": "plain"},
    )
    delete_response = client.delete(f"/api/notes/{missing_id}")

    assert update_response.status_code == 404
    assert delete_response.status_code == 404


def test_database_errors_return_safe_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_database_error(**_kwargs: object) -> list[note_repository.NoteRecord]:
        raise OperationalError("internal connection details")

    monkeypatch.setattr(note_repository, "list_notes", raise_database_error)

    response = client.get("/api/notes")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is temporarily unavailable."}
    assert "internal connection details" not in response.text


def test_confirmed_llm_draft_can_create_and_update_notes(client: TestClient) -> None:
    token = uuid4().hex
    output_text = f"Generated draft {token}"
    output_id: int | None = None
    created_note_id: int | None = None
    target_note_id: int | None = None

    try:
        output = output_repository.create_output(
            prompt=f"Create a note {token}",
            output_text=output_text,
            provider="mock_synthetic",
            model="ai-notes-mock-v1",
            parameters={"synthetic": True},
            sha256=hashlib.sha256(output_text.encode("utf-8")).hexdigest(),
            created_at=datetime.now(UTC),
            duration_ms=0,
        )
        output_id = output.id

        created_response = client.post(
            "/api/notes/from-output",
            json={
                "output_id": output_id,
                "title": f"Draft {token}",
                "content": f"Edited {output_text}",
                "content_format": "plain",
            },
        )
        assert created_response.status_code == 201
        created = created_response.json()
        created_note_id = created["id"]
        assert created["content"] == f"Edited {output_text}"
        assert created["source_output_id"] == output_id

        target_response = client.post(
            "/api/notes",
            json={"title": f"Target {token}", "content": "Existing content"},
        )
        assert target_response.status_code == 201
        target = target_response.json()
        target_note_id = target["id"]

        inserted_response = client.post(
            f"/api/notes/{target_note_id}/from-output",
            json={
                "output_id": output_id,
                "content": f"Existing content\n\n{output_text}",
                "content_format": "plain",
            },
        )
        assert inserted_response.status_code == 200
        inserted = inserted_response.json()
        assert inserted["title"] == target["title"]
        assert inserted["content"].endswith(output_text)
        assert inserted["source_output_id"] == output_id
    finally:
        for note_id in (created_note_id, target_note_id):
            if note_id is not None:
                client.delete(f"/api/notes/{note_id}")
        if output_id is not None:
            with open_database_connection() as connection:
                connection.execute(
                    "DELETE FROM llm_outputs WHERE id = %s",
                    (output_id,),
                )


def test_note_from_output_rejects_unknown_archive(client: TestClient) -> None:
    response = client.post(
        "/api/notes/from-output",
        json={
            "output_id": 9_223_372_036_854_775_807,
            "title": "Missing source",
            "content": "Draft",
            "content_format": "plain",
        },
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Archived LLM output not found."}
