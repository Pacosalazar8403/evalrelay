"""The EvalRelay HTTP API."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from evalrelay import __version__
from evalrelay.config import Settings
from evalrelay.db import make_engine, ping

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create the connection pool at startup and close it at shutdown."""
    settings = Settings()
    app.state.engine = make_engine(settings.database_url.get_secret_value())
    try:
        yield
    finally:
        app.state.engine.dispose()


app = FastAPI(
    title="EvalRelay",
    description="A background job runner for AI evaluations.",
    version=__version__,
    lifespan=lifespan,
)


def get_engine(request: Request) -> Engine:
    """The pool created at startup. Tests can swap in a different one."""
    engine: Engine = request.app.state.engine
    return engine


@app.get("/health")
def health() -> dict[str, str]:
    """The process is up. This doesn't touch the database on purpose.

    If it did, a short database outage would make every API container look
    broken and get restarted, which wouldn't fix anything.
    """
    return {"status": "ok", "version": __version__}


@app.get("/ready")
def ready(engine: Annotated[Engine, Depends(get_engine)]) -> dict[str, str]:
    """The API can do real work, which means the database answers."""
    try:
        ping(engine)
    except SQLAlchemyError as error:
        logger.warning("database is not reachable", exc_info=error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The database is not reachable.",
        ) from error
    return {"status": "ready"}
