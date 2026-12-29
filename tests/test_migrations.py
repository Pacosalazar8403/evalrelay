"""Tests for the migrations."""

import pytest
from alembic import command
from alembic.config import Config


@pytest.mark.usefixtures("database_url")
def test_the_models_match_the_migrations(alembic_config: Config) -> None:
    command.check(alembic_config)


@pytest.mark.usefixtures("database_url")
def test_the_migrations_can_be_undone_and_redone(alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
