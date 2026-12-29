"""Reading and writing jobs."""

from uuid import UUID

from sqlalchemy import case, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalrelay.models import Job, JobStatus
from evalrelay.schemas import JobCreate

# FOR UPDATE locks the job this worker picked. SKIP LOCKED makes the others move on to the
# next one instead of waiting for it.
#
# This is plain SQL so 'queued' is part of the query. As a parameter, PostgreSQL couldn't
# always tell that the partial index applies.
CLAIM_NEXT_JOB = """
    UPDATE jobs
    SET status = 'running', worker_id = :worker_id, started_at = now()
    WHERE id = (
        SELECT id FROM jobs
        WHERE status = 'queued'
        ORDER BY priority DESC, created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING *
"""


class IdempotencyConflictError(Exception):
    """The idempotency key was already used for a different job."""


class JobFinishedError(Exception):
    """The job already finished, so it can't be canceled."""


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


def list_jobs(
    session: Session, status: JobStatus | None, before: UUID | None, limit: int
) -> tuple[list[Job], bool]:
    """One page of jobs, newest first. The second value is True if there are more."""
    query = select(Job).order_by(Job.id.desc())
    if status is not None:
        query = query.where(Job.status == status)
    if before is not None:
        query = query.where(Job.id < before)

    # One extra row tells us if there's another page, without counting them all.
    jobs = list(session.scalars(query.limit(limit + 1)))
    return jobs[:limit], len(jobs) > limit


def cancel_job(session: Session, job_id: UUID) -> Job | None:
    """Cancel a job, or ask its worker to stop. Returns None if there's no such job."""
    # One statement, so a worker can't take the job between a check and an update.
    # If a worker is taking it right now, this waits and then sees it as running.
    job: Job | None = session.scalar(
        update(Job)
        .where(Job.id == job_id, Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
        .values(
            status=case(
                (Job.status == JobStatus.QUEUED, JobStatus.CANCELED), else_=JobStatus.CANCELING
            ),
            finished_at=case((Job.status == JobStatus.QUEUED, func.now())),
        )
        .returning(Job)
    )
    session.commit()
    if job is not None:
        return job

    job = session.get(Job, job_id)
    # Canceling twice is fine. The caller gets what they asked for.
    if job is None or job.status in (JobStatus.CANCELING, JobStatus.CANCELED):
        return job
    raise JobFinishedError


def claim_job(session: Session, worker_id: UUID) -> Job | None:
    """Take the next job from the queue. Returns None if there's nothing to do."""
    statement = select(Job).from_statement(text(CLAIM_NEXT_JOB))
    job: Job | None = session.scalar(statement, {"worker_id": worker_id})
    # Commit right away. Holding the lock while the job runs would mean a transaction
    # that stays open for minutes.
    session.commit()
    return job
