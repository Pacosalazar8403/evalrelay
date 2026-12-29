"""The connection to PostgreSQL."""

from sqlalchemy import Engine, create_engine, text

CONNECT_TIMEOUT_SECONDS = 3


def make_engine(database_url: str) -> Engine:
    """Create the connection pool. It connects on first use, not here."""
    return create_engine(
        database_url,
        # Replaces connections that died while idle, like after a database restart.
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def ping(engine: Engine) -> None:
    """Run a trivial query. Raises SQLAlchemyError if the database can't answer."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
