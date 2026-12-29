"""Tests for the health and readiness endpoints."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from evalrelay import __version__
from evalrelay.app import app, get_engine
from evalrelay.db import make_engine


@pytest.fixture
def broken_engine() -> Iterator[Engine]:
    """An engine for a database that isn't there. Nothing listens on port 1."""
    engine = make_engine("postgresql+psycopg://nobody:hunter2@127.0.0.1:1/nothing")
    yield engine
    engine.dispose()


def test_health_reports_the_version(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_ready_when_the_database_answers(client: TestClient) -> None:
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_not_ready_when_the_database_is_down(client: TestClient, broken_engine: Engine) -> None:
    app.dependency_overrides[get_engine] = lambda: broken_engine

    response = client.get("/ready")

    assert response.status_code == 503
    # The caller gets a generic message, with no host, user, or driver error.
    assert response.json() == {"detail": "The database is not reachable."}


def test_healthy_even_when_the_database_is_down(client: TestClient, broken_engine: Engine) -> None:
    app.dependency_overrides[get_engine] = lambda: broken_engine

    assert client.get("/health").status_code == 200


def test_ready_after_the_database_drops_the_connection(
    client: TestClient, database_url: str
) -> None:
    engine: Engine = app.state.engine
    with engine.connect() as connection:
        pid = connection.scalar(text("SELECT pg_backend_pid()"))

    # Kill the idle connection from outside, like a database restart would.
    other_engine = make_engine(database_url)
    with other_engine.connect() as connection:
        connection.execute(text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid})
    other_engine.dispose()

    assert client.get("/ready").status_code == 200
