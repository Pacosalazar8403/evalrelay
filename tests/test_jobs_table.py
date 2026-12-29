"""Tests for the rules the jobs table enforces, whoever writes to it."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from evalrelay.models import Job, JobStatus

FINISHED = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD, JobStatus.CANCELED}


def make_job(status: str = JobStatus.QUEUED, finished_at: datetime | None = None) -> Job:
    return Job(job_type="demo", payload={}, status=status, finished_at=finished_at)


def test_a_new_job_starts_queued(session: Session) -> None:
    job = Job(job_type="demo", payload={"split": "dev"})
    session.add(job)
    session.commit()

    assert job.id.version == 7
    assert job.status == JobStatus.QUEUED
    assert job.priority == 0
    assert job.payload == {"split": "dev"}
    assert job.created_at.tzinfo is not None
    assert job.finished_at is None


# Fails if someone adds a status to the enum but forgets the migration.
@pytest.mark.parametrize("status", list(JobStatus))
def test_every_status_is_accepted(session: Session, status: JobStatus) -> None:
    session.add(make_job(status, datetime.now(UTC) if status in FINISHED else None))
    session.commit()


def test_an_unknown_status_is_rejected(session: Session) -> None:
    session.add(make_job("banana"))

    with pytest.raises(IntegrityError, match="ck_jobs_status"):
        session.commit()


@pytest.mark.parametrize("status", sorted(FINISHED))
def test_a_finished_job_needs_a_finish_time(session: Session, status: JobStatus) -> None:
    session.add(make_job(status))

    with pytest.raises(IntegrityError, match="ck_jobs_finished_at"):
        session.commit()


@pytest.mark.parametrize("status", sorted(set(JobStatus) - FINISHED))
def test_an_unfinished_job_has_no_finish_time(session: Session, status: JobStatus) -> None:
    session.add(make_job(status, datetime.now(UTC)))

    with pytest.raises(IntegrityError, match="ck_jobs_finished_at"):
        session.commit()


def test_an_idempotency_key_is_used_once(session: Session) -> None:
    session.add(Job(job_type="demo", payload={}, idempotency_key="abc"))
    session.commit()
    session.add(Job(job_type="demo", payload={}, idempotency_key="abc"))

    with pytest.raises(IntegrityError, match="uq_jobs_idempotency_key"):
        session.commit()


def test_jobs_without_an_idempotency_key_dont_conflict(session: Session) -> None:
    session.add_all([make_job(), make_job()])
    session.commit()


def test_an_empty_result_is_stored_as_null(session: Session) -> None:
    session.add(Job(job_type="demo", payload={}, result=None))
    session.commit()

    assert session.scalar(select(Job).where(Job.result.is_(None))) is not None


def test_the_queue_index_gives_the_next_job_without_sorting(session: Session) -> None:
    # The table is almost empty, so PostgreSQL would scan it all unless told not to.
    session.execute(text("SET LOCAL enable_seqscan = off"))
    query = (
        "EXPLAIN SELECT id FROM jobs WHERE status = 'queued' "
        "ORDER BY priority DESC, created_at LIMIT 1"
    )

    plan = "\n".join(session.scalars(text(query)))

    assert "ix_jobs_queue" in plan
    assert "Sort" not in plan
