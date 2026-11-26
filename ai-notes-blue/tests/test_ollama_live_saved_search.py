"""Opt-in end-to-end coverage for Ollama Live Smart Search provenance."""

import hashlib
import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.config import DatabaseConfigurationError, get_database_settings
from backend.db.connection import open_database_connection
from backend.db.initialize import initialize_database
from backend.main import app

pytestmark = [pytest.mark.integration, pytest.mark.ollama_live]
RUN_OLLAMA_LIVE = os.getenv("RUN_OLLAMA_LIVE_TESTS", "").strip() == "1"


@pytest.fixture(scope="module", autouse=True)
def initialized_database() -> None:
    if not RUN_OLLAMA_LIVE:
        pytest.skip("Set RUN_OLLAMA_LIVE_TESTS=1 to run the Ollama Live cycle.")
    try:
        get_database_settings()
    except DatabaseConfigurationError:
        pytest.skip("DATABASE_URL is not configured")
    initialize_database(include_seed=False)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_ollama_live_generation_filter_t1_and_t2(client: TestClient) -> None:
    token = f"ollama-live-{uuid4().hex}"
    output_id: int | None = None
    preview_id: str | None = None
    search_id: int | None = None
    note_id: int | None = None

    try:
        generated = client.post(
            "/api/llm/generate",
            json={
                "source": "ollama",
                "prompt": (
                    "Réponds uniquement avec ce mot-clé, sans explication : "
                    f"{token}"
                ),
                "options": {"temperature": 0, "num_predict": 80},
            },
        )
        assert generated.status_code == 200
        output = generated.json()
        output_id = output["output_id"]
        assert output["provider"] == "ollama"
        assert output["archived"] is True
        assert output["sha256"] == hashlib.sha256(
            output["output_text"].encode("utf-8")
        ).hexdigest()

        preview_response = client.post(
            "/api/searches/from-output/preview",
            json={"output_id": output_id},
        )
        assert preview_response.status_code == 200
        preview = preview_response.json()
        preview_id = preview["preview_id"]

        keyword = preview["filter"]["keyword"]
        note_response = client.post(
            "/api/notes",
            json={
                "title": f"Vérification {keyword}",
                "content": f"La note contient exactement {keyword}.",
            },
        )
        assert note_response.status_code == 201
        note_id = note_response.json()["id"]

        saved_response = client.post(
            "/api/searches/from-output",
            json={"name": f"Live {token[:24]}", "preview_id": preview_id},
        )
        assert saved_response.status_code == 201
        saved = saved_response.json()
        search_id = saved["id"]
        assert saved["source_output_id"] == output_id

        with open_database_connection() as connection:
            persisted = connection.execute(
                """
                SELECT saved.filter_json,
                       saved.source_output_id,
                       saved.source_preview_id,
                       preview.consumed_at IS NOT NULL
                FROM saved_searches AS saved
                JOIN ai_search_filter_previews AS preview
                  ON preview.id = saved.source_preview_id
                WHERE saved.id = %s
                """,
                (search_id,),
            ).fetchone()
        assert persisted is not None
        assert persisted[0] == preview["filter"]
        assert persisted[1] == output_id
        assert str(persisted[2]) == preview_id
        assert persisted[3] is True

        replay = client.post(f"/api/searches/{search_id}/run")
        assert replay.status_code == 200
        assert replay.json()["filter"] == preview["filter"]
        assert note_id in {item["id"] for item in replay.json()["notes"]}
    finally:
        if search_id is not None:
            client.delete(f"/api/searches/{search_id}")
        if note_id is not None:
            client.delete(f"/api/notes/{note_id}")
        if preview_id is not None:
            with open_database_connection() as connection:
                connection.execute(
                    "DELETE FROM ai_search_filter_previews WHERE id = %s",
                    (preview_id,),
                )
        if output_id is not None:
            with open_database_connection() as connection:
                connection.execute(
                    "DELETE FROM llm_outputs WHERE id = %s",
                    (output_id,),
                )
