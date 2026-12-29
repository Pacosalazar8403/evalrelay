"""Reading and writing jobs."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalrelay.models import Job
from evalrelay.schemas import JobCreate


class IdempotencyConflictError(Exception):
    """The idempotency key was already used for a different job."""


def submit_job(
    session: Session, request: JobCreate, idempotency_key: str | None
) -> tuple[Job, bool]:
    """Save a job, or find the one already saved with this key.

    The second value is True when the job is new.
    """
    values = request.model_dump(mode="json")

    # Checking for the key first would let two requests both find nothing and both insert.
    # Here PostgreSQL decides which one wins, and the other gets no row back.
    job = session.scalar(
        insert(Job)
        .values(**values, idempotency_key=idempotency_key)
        .on_conflict_do_nothing(index_elements=[Job.idempotency_key])
        .returning(Job)
    )
    session.commit()
    if job is not None:
        return job, True

    existing = session.scalars(select(Job).where(Job.idempotency_key == idempotency_key)).one()
    if any(getattr(existing, name) != value for name, value in values.items()):
        raise IdempotencyConflictError
    return existing, False
