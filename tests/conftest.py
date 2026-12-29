"""Shared fixtures."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from evalrelay.app import app
from evalrelay.db import make_engine

# The server from compose.yaml, unless the environment names another one.
SERVER_URL = os.environ.get(
    "EVALRELAY_TEST_DATABASE_URL",
    "postgresql+psycopg://evalrelay:evalrelay@127.0.0.1:5432/evalrelay",
)

# The tests drop this database on every run, so it's never the one used for development.
TEST_DATABASE = "evalrelay_test"


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(scope="session")
def migrated_database_url(alembic_config: Config) -> str:
    """A new database, built by running the real migrations."""
    # CREATE DATABASE can't run inside a transaction.
    server = create_engine(SERVER_URL, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    server.dispose()

    url = make_url(SERVER_URL).set(database=TEST_DATABASE)
    database_url = url.render_as_string(hide_password=False)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("EVALRELAY_DATABASE_URL", database_url)
        command.upgrade(alembic_config, "head")
    return database_url


@pytest.fixture
def database_url(migrated_database_url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The test database with no jobs in it."""
    monkeypatch.setenv("EVALRELAY_DATABASE_URL", migrated_database_url)
    engine = make_engine(migrated_database_url)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE jobs"))
    engine.dispose()
    return migrated_database_url


@pytest.fixture
def session(database_url: str) -> Iterator[Session]:
    engine = make_engine(database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    """A test client connected to the test database."""
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
