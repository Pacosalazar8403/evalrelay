"""Runs the migrations. Alembic loads this file."""

from alembic import context

from evalrelay.config import Settings
from evalrelay.db import make_engine
from evalrelay.models import Base

engine = make_engine(Settings().database_url.get_secret_value())

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()

engine.dispose()
