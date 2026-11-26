"""API and provider tests for explicit LLM archiving and Replay."""

import hashlib
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.db import llm_outputs as output_repository
from backend.main import app
from backend.routes import llm as llm_routes
from llm.replay import ReplayProvider

OUTPUT_TEXT = "Réponse archivée exacte, affichée comme du texte."
OUTPUT_SHA = hashlib.sha256(OUTPUT_TEXT.encode("utf-8")).hexdigest()
CREATED_AT = datetime(2026, 11, 18, 10, 15, tzinfo=UTC)


def archived_record(output_id: int = 42) -> output_repository.LLMOutputRecord:
    return output_repository.LLMOutputRecord(
        id=output_id,
        prompt="Explique le Zero Trust.",
        output_text=OUTPUT_TEXT,
        provider="ollama",
        model="qwen2.5:3b",
        parameters={"temperature": 0.2},
        sha256=OUTPUT_SHA,
        created_at=CREATED_AT,
        duration_ms=1250,
        origin_id=None,
    )


def archive_payload() -> dict[str, object]:
    return {
        "provider": "ollama",
        "model": "qwen2.5:3b",
        "prompt": "Explique le Zero Trust.",
        "output_text": OUTPUT_TEXT,
        "parameters": {"temperature": 0.2},
        "created_at": CREATED_AT.isoformat(),
        "duration_ms": 1250,
        "sha256": OUTPUT_SHA,
    }


def test_archive_output_requires_confirmation_route_and_preserves_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_output(**values: object) -> output_repository.LLMOutputRecord:
        captured.update(values)
        return archived_record()

    monkeypatch.setattr(output_repository, "create_output", fake_create_output)

    with TestClient(app) as client:
        response = client.post("/api/llm/outputs", json=archive_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["output_id"] == 42
    assert body["archived"] is True
    assert body["sha256"] == OUTPUT_SHA
    assert captured["provider"] == "ollama"
    assert captured["duration_ms"] == 1250


def test_archive_rejects_a_hash_that_does_not_match_the_text() -> None:
    payload = archive_payload()
    payload["sha256"] = "0" * 64

    with TestClient(app) as client:
        response = client.post("/api/llm/outputs", json=payload)

    assert response.status_code == 422


def test_history_list_and_detail_use_archived_database_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = archived_record()
    monkeypatch.setattr(
        output_repository,
        "list_outputs",
        lambda **_kwargs: [record],
    )
    monkeypatch.setattr(
        output_repository,
        "get_output",
        lambda output_id: record if output_id == record.id else None,
    )

    with TestClient(app) as client:
        listed = client.get("/api/llm/outputs")
        detail = client.get(f"/api/llm/outputs/{record.id}")
        missing = client.get("/api/llm/outputs/999")

    assert listed.status_code == 200
    assert listed.json()[0]["output_text"] == OUTPUT_TEXT
    assert detail.status_code == 200
    assert detail.json()["parameters"] == {"temperature": 0.2}
    assert missing.status_code == 404


def test_replay_returns_exact_text_and_original_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = archived_record()
    provider = ReplayProvider(lambda output_id: record if output_id == record.id else None)
    monkeypatch.setitem(llm_routes.providers, "replay", provider)

    with TestClient(app) as client:
        response = client.post(
            "/api/llm/generate",
            json={
                "prompt": record.prompt,
                "source": "replay",
                "options": {"output_id": record.id},
            },
        )

    assert response.status_code == 200
    replay = response.json()
    assert replay["provider"] == "replay"
    assert replay["origin_id"] == record.id
    assert replay["output_text"] == record.output_text
    assert replay["sha256"] == record.sha256
    assert replay["model"] == record.model
    assert replay["archived"] is False
    assert replay["parameters"]["origin_provider"] == "ollama"


def test_replay_rejects_missing_or_unknown_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(llm_routes.providers, "replay", ReplayProvider(lambda _id: None))

    with TestClient(app) as client:
        invalid = client.post(
            "/api/llm/generate",
            json={"prompt": "Replay", "source": "replay", "options": {}},
        )
        missing = client.post(
            "/api/llm/generate",
            json={
                "prompt": "Replay",
                "source": "replay",
                "options": {"output_id": 999},
            },
        )

    assert invalid.status_code == 422
    assert missing.status_code == 404
