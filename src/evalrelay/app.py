"""The EvalRelay HTTP API."""

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from evalrelay import __version__
from evalrelay.config import Settings
from evalrelay.db import make_engine, ping
from evalrelay.jobs import (
    IdempotencyConflictError,
    JobFinishedError,
    cancel_job,
    list_jobs,
    submit_job,
)
from evalrelay.models import Job, JobStatus
from evalrelay.schemas import JobCreate, JobList, JobRead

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


def get_session(engine: Annotated[Engine, Depends(get_engine)]) -> Iterator[Session]:
    """One database session per request."""
    # Without expire_on_commit=False, reading a job after a commit would query it again.
    with Session(engine, expire_on_commit=False) as session:
        yield session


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


@app.post(
    "/jobs",
    status_code=status.HTTP_201_CREATED,
    response_model=JobRead,
    responses={
        200: {"model": JobRead, "description": "This job was already submitted"},
        409: {"description": "The idempotency key was used for a different job"},
    },
)
def create_job(
    request: JobCreate,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=255)] = None,
) -> Job:
    """Submit a job. It waits in the queue until a worker takes it.

    Send an `Idempotency-Key` header to make retries safe: sending the same
    job again with the same key returns the first one instead of a copy.
    """
    try:
        job, created = submit_job(session, request, idempotency_key)
    except IdempotencyConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This idempotency key was already used for a different job.",
        ) from error

    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/jobs/{job.id}"
    return job


@app.get("/jobs")
def read_jobs(
    session: Annotated[Session, Depends(get_session)],
    job_status: Annotated[JobStatus | None, Query(alias="status")] = None,
    before: Annotated[UUID | None, Query(description="Only jobs older than this one.")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> JobList:
    """List jobs, newest first."""
    jobs, has_more = list_jobs(session, job_status, before, limit)
    return JobList(
        jobs=[JobRead.model_validate(job) for job in jobs],
        next_before=jobs[-1].id if has_more else None,
    )


@app.get(
    "/jobs/{job_id}",
    response_model=JobRead,
    responses={404: {"description": "No job has this id"}},
)
def read_job(job_id: UUID, session: Annotated[Session, Depends(get_session)]) -> Job:
    """Check a job's status, and its result once it's finished."""
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job has this id.")
    return job


@app.post(
    "/jobs/{job_id}/cancel",
    response_model=JobRead,
    responses={
        404: {"description": "No job has this id"},
        409: {"description": "The job already finished"},
    },
)
def request_cancel(job_id: UUID, session: Annotated[Session, Depends(get_session)]) -> Job:
    """Cancel a job.

    A queued job is `canceled` right away. A running job becomes `canceling`
    until its worker stops it. Canceling the same job twice is safe.
    """
    try:
        job = cancel_job(session, job_id)
    except JobFinishedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This job already finished."
        ) from error
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job has this id.")
    return job
