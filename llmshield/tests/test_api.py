"""API-level regression tests for LLMShield."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from llmshield.api import create_app


@pytest.fixture
def client():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(db_fd)
    os.environ["LLMSHIELD_AUDIT_PATH"] = db_path
    os.environ["LLMSHIELD_AUDIT_TOKEN"] = "a" * 64
    os.environ["LLMSHIELD_SERVICE_TOKEN"] = "b" * 64
    app = create_app()
    with TestClient(app) as c:
        yield c
    try:
        os.unlink(db_path)
    except OSError:
        pass


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200


def test_guard_html_requires_auth(client):
    r = client.post("/api/v1/guard/html", json={"value": "<p>hi</p>"})
    assert r.status_code == 401


def test_guard_sql_requires_auth(client):
    r = client.post("/api/v1/guard/sql", json={"value": "SELECT 1"})
    assert r.status_code == 401


def test_guard_url_requires_auth(client):
    r = client.post("/api/v1/guard/url", json={"value": "http://example.com"})
    assert r.status_code == 401


def test_guard_filter_requires_auth(client):
    r = client.post("/api/v1/guard/filter", json={"value": "{}"})
    assert r.status_code == 401


def test_observations_requires_auth(client):
    r = client.post("/api/v1/observations", json={
        "scenario": "test", "variant": "test", "control_type": "red",
        "succeeded": True, "provenance": "test", "evidence_ref": "test", "run_id": "test",
    })
    assert r.status_code == 401


def test_dashboard_requires_auth(client):
    r = client.get("/dashboard")
    assert r.status_code == 401


def test_guard_html_with_auth(client):
    token = "b" * 64
    r = client.post("/api/v1/guard/html", json={"value": "<p>hi</p>"},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert "status" in r.json()


def test_guard_sql_with_auth(client):
    token = "b" * 64
    r = client.post("/api/v1/guard/sql", json={"value": "DROP TABLE notes"},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["status"] == "DENY"


def test_observations_with_auth(client):
    token = "a" * 64
    body = {
        "scenario": "test", "variant": "test", "control_type": "red",
        "succeeded": True, "input_sha256": "a" * 64,
        "latency_ms": 10.0, "provenance": "test", "evidence_ref": "test", "run_id": "test",
    }
    r = client.post("/api/v1/observations", json=body,
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201