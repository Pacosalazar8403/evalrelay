"""Tests for canceling a job."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from evalrelay.models import Job, JobStatus


def add_job(session: Session, status: JobStatus, finished_at: datetime | None = None) -> Job:
    job = Job(job_type="demo", payload={}, status=status, finished_at=finished_at)
    session.add(job)
    session.commit()
    return job


def test_a_queued_job_is_canceled_right_away(client: TestClient, session: Session) -> None:
    job = add_job(session, JobStatus.QUEUED)

    response = client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "canceled"
    assert response.json()["finished_at"] is not None


def test_a_running_job_waits_for_its_worker_to_stop(client: TestClient, session: Session) -> None:
    job = add_job(session, JobStatus.RUNNING)

    response = client.post(f"/jobs/{job.id}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "canceling"
    assert response.json()["finished_at"] is None


@pytest.mark.parametrize("status", [JobStatus.QUEUED, JobStatus.RUNNING])
def test_canceling_twice_changes_nothing(
    client: TestClient, session: Session, status: JobStatus
) -> None:
    job = add_job(session, status)

    first = client.post(f"/jobs/{job.id}/cancel")
    second = client.post(f"/jobs/{job.id}/cancel")

    assert second.status_code == 200
    assert second.json() == first.json()


@pytest.mark.parametrize("status", [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD])
def test_a_finished_job_cant_be_canceled(
    client: TestClient, session: Session, status: JobStatus
) -> None:
    job = add_job(session, status, datetime.now(UTC))

    assert client.post(f"/jobs/{job.id}/cancel").status_code == 409
    assert client.get(f"/jobs/{job.id}").json()["status"] == status


def test_canceling_an_unknown_job_is_a_404(client: TestClient) -> None:
    response = client.post("/jobs/00000000-0000-7000-8000-000000000000/cancel")

    assert response.status_code == 404


def test_canceling_while_a_worker_takes_the_job(client: TestClient, session: Session) -> None:
    job = add_job(session, JobStatus.QUEUED)
    job_id = job.id

    # A worker marks the job as running but hasn't committed yet.
    job.status = JobStatus.RUNNING
    session.flush()

    with ThreadPoolExecutor(1) as pool:
        cancel = pool.submit(client.post, f"/jobs/{job_id}/cancel")
        wait_until_blocked(session)
        session.commit()
        response = cancel.result(timeout=10)

    # Marking it canceled here would leave a worker running a canceled job.
    assert response.json()["status"] == "canceling"


def wait_until_blocked(session: Session) -> None:
    """Wait until another connection is stuck on a lock."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if session.scalar(query):
            return
        # PostgreSQL keeps one snapshot of this view for the whole transaction.
        session.execute(text("SELECT pg_stat_clear_snapshot()"))
        time.sleep(0.01)
    raise AssertionError("nothing was waiting for a lock")
