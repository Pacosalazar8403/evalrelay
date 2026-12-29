"""Tests for how workers take jobs from the queue."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from evalrelay.db import make_engine
from evalrelay.jobs import CLAIM_NEXT_JOB, claim_job
from evalrelay.models import Job, JobStatus


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = make_engine(database_url)
    yield engine
    engine.dispose()


def add_job(session: Session, priority: int = 0) -> UUID:
    job = Job(job_type="demo", payload={}, priority=priority)
    session.add(job)
    session.commit()
    return job.id


def test_a_claimed_job_is_running(session: Session) -> None:
    job_id = add_job(session)
    worker_id = uuid4()

    job = claim_job(session, worker_id)

    assert job is not None
    assert job.id == job_id
    assert job.status == JobStatus.RUNNING
    assert job.worker_id == worker_id
    assert job.started_at is not None


def test_an_empty_queue_gives_nothing(session: Session) -> None:
    assert claim_job(session, uuid4()) is None


def test_higher_priority_goes_first_then_older(session: Session) -> None:
    old = add_job(session)
    new = add_job(session)
    urgent = add_job(session, priority=10)

    claimed = [claim_job(session, uuid4()) for _ in range(3)]

    assert [job.id for job in claimed if job] == [urgent, old, new]


@pytest.mark.parametrize("status", sorted(set(JobStatus) - {JobStatus.QUEUED}))
def test_only_queued_jobs_are_claimed(session: Session, status: JobStatus) -> None:
    unfinished = status in (JobStatus.RUNNING, JobStatus.CANCELING)
    finished_at = None if unfinished else datetime.now(UTC)
    session.add(Job(job_type="demo", payload={}, status=status, finished_at=finished_at))
    session.commit()

    assert claim_job(session, uuid4()) is None


def test_a_locked_job_is_skipped_without_waiting(engine: Engine, session: Session) -> None:
    first = add_job(session)
    second = add_job(session)

    # Another worker is in the middle of taking the first job.
    session.execute(select(Job.id).where(Job.id == first).with_for_update())
    with Session(engine, expire_on_commit=False) as other_session:
        # Without SKIP LOCKED this would wait forever, so fail instead.
        other_session.execute(text("SET lock_timeout = '1s'"))
        job = claim_job(other_session, uuid4())

    assert job is not None
    assert job.id == second


def test_many_workers_never_take_the_same_job(engine: Engine, session: Session) -> None:
    workers = 8
    session.add_all(Job(job_type="demo", payload={}) for _ in range(200))
    session.commit()
    job_ids = set(session.scalars(select(Job.id)))
    # Holds every worker until all of them are ready, so they really compete.
    barrier = Barrier(workers)

    def work() -> list[UUID]:
        worker_id = uuid4()
        claimed = []
        with Session(engine) as own_session:
            own_session.connection()
            barrier.wait(timeout=10)
            while job := claim_job(own_session, worker_id):
                claimed.append(job.id)
        return claimed

    with ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(work) for _ in range(workers)]
        claimed_by_worker = [future.result() for future in futures]

    claimed = [job_id for jobs in claimed_by_worker for job_id in jobs]
    assert len(claimed) == 200
    assert set(claimed) == job_ids
    # If one worker took them all, this test wouldn't prove anything.
    assert sum(1 for jobs in claimed_by_worker if jobs) > 1


def test_claiming_uses_the_queue_index(session: Session) -> None:
    # The table is almost empty, so PostgreSQL would scan it all unless told not to.
    session.execute(text("SET LOCAL enable_seqscan = off"))

    rows = session.scalars(text(f"EXPLAIN {CLAIM_NEXT_JOB}"), {"worker_id": uuid4()})
    plan = "\n".join(rows)

    assert "ix_jobs_queue" in plan
    assert "Sort" not in plan
