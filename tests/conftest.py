"""Shared fixtures."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from evalrelay.app import app

DEFAULT_DATABASE_URL = "postgresql+psycopg://evalrelay:evalrelay@127.0.0.1:5432/evalrelay"


@pytest.fixture
def database_url() -> str:
    """The database from compose.yaml, unless the environment names another one."""
    return os.environ.get("EVALRELAY_TEST_DATABASE_URL", DEFAULT_DATABASE_URL)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, database_url: str) -> Iterator[TestClient]:
    """A test client connected to a real PostgreSQL."""
    monkeypatch.setenv("EVALRELAY_DATABASE_URL", database_url)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
