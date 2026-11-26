"""Integration tests for the server-rendered interface shell."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.config import DatabaseConfigurationError, get_database_settings
from backend.db import notes as note_repository
from backend.db.initialize import initialize_database
from backend.main import app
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


def test_home_renders_real_notes_and_escapes_content(client: TestClient) -> None:
    token = uuid4().hex
    response = client.post(
        "/api/notes",
        json={
            "title": f"Visual test {token}",
            "content": "<script>unsafe()</script>",
            "content_format": "html",
        },
    )
    assert response.status_code == 201
    note_id = response.json()["id"]

    try:
        home_response = client.get("/")
        assert home_response.status_code == 200
        assert "Mes notes" in home_response.text
        assert f"Visual test {token}" in home_response.text
        assert "<script>unsafe()</script>" not in home_response.text
        assert "&lt;script&gt;unsafe()&lt;/script&gt;" in home_response.text
        assert 'aria-current="page"' in home_response.text
        assert 'id="new-note-button"' in home_response.text
        assert 'id="note-editor-modal"' in home_response.text
        assert 'id="delete-note-modal"' in home_response.text
        assert 'id="notes-search-input"' in home_response.text
        assert 'class="assistant-card dashboard-link-card"' in home_response.text
        assert 'href="/assistant"' in home_response.text
        assert 'href="/tools#smart-search"' in home_response.text
        assert "Prochainement" not in home_response.text
    finally:
        client.delete(f"/api/notes/{note_id}")


def test_static_design_system_is_served(client: TestClient) -> None:
    response = client.get("/static/css/app.css")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    assert "--color-primary" in response.text
    assert "@media (max-width: 679.98px)" in response.text


def test_browser_crud_javascript_is_served_safely(client: TestClient) -> None:
    response = client.get("/static/js/app.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert 'method: isUpdate ? "PUT" : "POST"' in response.text
    assert '{method: "DELETE"}' in response.text
    assert "textContent = note.title" in response.text
    assert "innerHTML" not in response.text


def test_assistant_page_exposes_real_sources_and_states(
    client: TestClient,
) -> None:
    response = client.get("/assistant")

    assert response.status_code == 200
    assert "Assistant IA" in response.text
    assert 'id="assistant-form"' in response.text
    assert 'value="mock" checked' in response.text
    assert 'value="ollama"' in response.text
    assert 'value="replay"' in response.text
    assert 'id="response-loading"' in response.text
    assert 'id="response-error"' in response.text
    assert 'id="response-result"' in response.text
    assert 'id="assistant-history"' in response.text
    assert 'id="archive-output-button"' in response.text
    assert 'id="create-note-from-output-button"' in response.text
    assert 'id="insert-output-into-note-button"' in response.text
    assert 'id="ai-note-draft-modal"' in response.text
    assert 'aria-current="page"' in response.text
    assert "/static/js/assistant.js" in response.text
    assert "/static/js/app.js" not in response.text


def test_assistant_javascript_renders_untrusted_output_as_text(
    client: TestClient,
) -> None:
    response = client.get("/static/js/assistant.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert 'requestJson("/api/llm/generate"' in response.text
    assert 'requestJson("/api/llm/outputs"' in response.text
    assert 'requestJson("/api/llm/outputs?limit=50"' in response.text
    assert 'requestJson("/api/notes/from-output"' in response.text
    assert "/from-output`" in response.text
    assert "generatedOutput.textContent = output.output_text" in response.text
    assert "excerpt.textContent = output.output_text" in response.text
    assert "navigator.clipboard.writeText" in response.text
    assert "innerHTML" not in response.text


def test_assistant_page_does_not_require_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_database_error(**_kwargs: object) -> list[note_repository.NoteRecord]:
        raise OperationalError("private database details")

    monkeypatch.setattr(note_repository, "list_notes", raise_database_error)

    response = client.get("/assistant")

    assert response.status_code == 200
    assert "private database details" not in response.text


def test_smart_tools_page_exposes_explicit_link_preview(
    client: TestClient,
) -> None:
    response = client.get("/tools")

    assert response.status_code == 200
    assert "Smart Tools" in response.text
    assert 'id="link-preview-form"' in response.text
    assert 'id="link-preview-url"' in response.text
    assert 'id="preview-link-button"' in response.text
    assert 'id="preview-loading"' in response.text
    assert 'id="preview-error"' in response.text
    assert 'id="preview-result"' in response.text
    assert 'id="structured-search-form"' in response.text
    assert 'id="search-keyword"' in response.text
    assert 'id="search-scope"' in response.text
    assert 'id="search-sort-order"' in response.text
    assert 'id="save-search-form"' in response.text
    assert 'id="saved-search-list"' in response.text
    assert "SQL paramétré côté serveur" in response.text
    assert "Protection SSRF active" in response.text
    assert "example.com" in response.text
    assert 'aria-current="page"' in response.text
    assert "/static/js/tools.js" in response.text


def test_smart_tools_javascript_uses_text_only_rendering(
    client: TestClient,
) -> None:
    response = client.get("/static/js/tools.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert 'fetch("/api/links/preview"' in response.text
    assert 'requestJson("/api/searches/run"' in response.text
    assert 'requestJson("/api/searches"' in response.text
    assert "runStructuredSearch({savedId:" in response.text
    assert "title.textContent = preview.title" in response.text
    assert "element.textContent = visible ? value" in response.text
    assert "heading.textContent = note.title" in response.text
    assert "excerptElement.textContent = truncate(note.content)" in response.text
    assert "navigator.clipboard.writeText" in response.text
    assert "innerHTML" not in response.text


def test_home_shows_safe_database_error_state(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_database_error() -> int:
        raise OperationalError("private database details")

    monkeypatch.setattr(note_repository, "count_notes", raise_database_error)

    response = client.get("/")

    assert response.status_code == 503
    assert "Impossible de charger vos notes" in response.text
    assert "private database details" not in response.text
