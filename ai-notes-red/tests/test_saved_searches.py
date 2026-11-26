"""Integration tests for structured and persisted searches."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.config import DatabaseConfigurationError, get_database_settings
from backend.db.initialize import initialize_database
from backend.main import app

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


def test_structured_search_can_be_saved_and_replayed(client: TestClient) -> None:
    token = uuid4().hex
    note_ids: list[int] = []
    saved_search_id: int | None = None

    try:
        title_note = client.post(
            "/api/notes",
            json={
                "title": f"Alpha {token}",
                "content": "No content match.",
            },
        )
        content_note = client.post(
            "/api/notes",
            json={
                "title": f"Zulu fixture {token[:8]}",
                "content": f"The exact marker is {token}.",
            },
        )
        assert title_note.status_code == 201
        assert content_note.status_code == 201
        note_ids = [title_note.json()["id"], content_note.json()["id"]]

        search_filter = {
            "keyword": f"  {token}  ",
            "scope": "all",
            "sort_order": "title_asc",
            "limit": 25,
        }
        run_response = client.post(
            "/api/searches/run",
            json={"filter": search_filter},
        )
        assert run_response.status_code == 200
        run_result = run_response.json()
        assert run_result["filter"]["keyword"] == token
        assert run_result["total"] == 2
        assert [note["id"] for note in run_result["notes"]] == note_ids

        create_response = client.post(
            "/api/searches",
            json={"name": f"  Recherche {token[:8]}  ", "filter": search_filter},
        )
        assert create_response.status_code == 201
        saved = create_response.json()
        saved_search_id = saved["id"]
        assert saved["name"] == f"Recherche {token[:8]}"
        assert saved["filter"] == run_result["filter"]

        list_response = client.get("/api/searches")
        assert list_response.status_code == 200
        assert saved_search_id in {
            item["id"] for item in list_response.json()
        }

        replay_response = client.post(
            f"/api/searches/{saved_search_id}/run"
        )
        assert replay_response.status_code == 200
        replay = replay_response.json()
        assert replay["filter"] == saved["filter"]
        assert [note["id"] for note in replay["notes"]] == note_ids

        delete_response = client.delete(f"/api/searches/{saved_search_id}")
        assert delete_response.status_code == 204
        saved_search_id = None
    finally:
        if saved_search_id is not None:
            client.delete(f"/api/searches/{saved_search_id}")
        for note_id in note_ids:
            client.delete(f"/api/notes/{note_id}")


def test_structured_search_scope_is_enforced(client: TestClient) -> None:
    token = uuid4().hex
    note_ids: list[int] = []

    try:
        title_note = client.post(
            "/api/notes",
            json={"title": f"Title {token}", "content": "Nothing here."},
        )
        content_note = client.post(
            "/api/notes",
            json={"title": "Content-only fixture", "content": token},
        )
        note_ids = [title_note.json()["id"], content_note.json()["id"]]

        title_only = client.post(
            "/api/searches/run",
            json={"filter": {"keyword": token, "scope": "title"}},
        )
        content_only = client.post(
            "/api/searches/run",
            json={"filter": {"keyword": token, "scope": "content"}},
        )

        assert title_only.status_code == 200
        assert [note["id"] for note in title_only.json()["notes"]] == [note_ids[0]]
        assert content_only.status_code == 200
        assert [note["id"] for note in content_only.json()["notes"]] == [note_ids[1]]
    finally:
        for note_id in note_ids:
            client.delete(f"/api/notes/{note_id}")


@pytest.mark.parametrize(
    "search_filter",
    [
        {"keyword": "   "},
        {"keyword": "valid", "scope": "database"},
        {"keyword": "valid", "sort_order": "DROP TABLE notes"},
        {"keyword": "valid", "limit": 1000},
        {"keyword": "valid", "sql": "SELECT * FROM notes"},
    ],
)
def test_structured_search_rejects_unapproved_filters(
    client: TestClient,
    search_filter: dict[str, object],
) -> None:
    response = client.post(
        "/api/searches/run",
        json={"filter": search_filter},
    )

    assert response.status_code == 422


def test_missing_saved_search_returns_404(client: TestClient) -> None:
    missing_id = 9_223_372_036_854_775_807

    read_response = client.get(f"/api/searches/{missing_id}")
    run_response = client.post(f"/api/searches/{missing_id}/run")
    delete_response = client.delete(f"/api/searches/{missing_id}")

    assert read_response.status_code == 404
    assert run_response.status_code == 404
    assert delete_response.status_code == 404
