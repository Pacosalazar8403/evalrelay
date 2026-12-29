"""Tests for the settings."""

import pytest
from pydantic import ValidationError

from evalrelay.config import Settings


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVALRELAY_DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings()


def test_printing_settings_hides_the_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVALRELAY_DATABASE_URL", "postgresql+psycopg://me:hunter2@db/jobs")

    assert "hunter2" not in repr(Settings())
