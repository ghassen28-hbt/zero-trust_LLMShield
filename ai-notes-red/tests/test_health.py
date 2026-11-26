"""Tests for the public health-check endpoint."""

from fastapi.testclient import TestClient

from backend.main import app


def test_health_returns_service_metadata() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {
        "status": "ok",
        "service": "ai-notes",
        "version": "0.1.0",
    }
