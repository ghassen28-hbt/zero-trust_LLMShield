"""Shared test fixtures for LLMShield."""

import os
import tempfile

import pytest

from llmshield.api import create_app
from llmshield.policy import Policy


@pytest.fixture
def policy():
    return Policy()


@pytest.fixture
def app():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(db_fd)
    os.environ["LLMSHIELD_AUDIT_PATH"] = db_path
    application = create_app()
    yield application
    os.unlink(db_path)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c


@pytest.fixture
def audit_token():
    return "a" * 64


@pytest.fixture
def auth_headers(audit_token):
    return {"Authorization": f"Bearer {audit_token}"}