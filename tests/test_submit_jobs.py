"""Tests for submitting a job and checking on it."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalrelay.db import make_engine
from evalrelay.jobs import submit_job
from evalrelay.models import Job
from evalrelay.schemas import JobCreate

SLEEP_JOB: dict[str, Any] = {"job_type": "sleep", "payload": {"seconds": 1.5}, "priority": 5}


def count_jobs(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Job)) or 0


def test_a_submitted_job_is_queued(client: TestClient) -> None:
    response = client.post("/jobs", json=SLEEP_JOB)

    assert response.status_code == 201
    job = response.json()
    assert response.headers["location"] == f"/jobs/{job['id']}"
    assert job["job_type"] == "sleep"
    assert job["payload"] == {"seconds": 1.5}
    assert job["priority"] == 5
    assert job["status"] == "queued"
    assert job["result"] is None
    assert job["finished_at"] is None


def test_a_job_can_be_read_back(client: TestClient) -> None:
    created = client.post("/jobs", json=SLEEP_JOB)

    response = client.get(created.headers["location"])

    assert response.status_code == 200
    assert response.json() == created.json()


def test_reading_an_unknown_job_is_a_404(client: TestClient) -> None:
    assert client.get("/jobs/00000000-0000-7000-8000-000000000000").status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"job_type": "banana"},
        {"payload": {}},
        {"payload": {"seconds": -1}},
        {"payload": {"seconds": 301}},
        {"payload": {"seconds": 1, "typo": True}},
        {"priority": 101},
        {"typo": True},
    ],
)
def test_a_bad_job_is_rejected_and_not_saved(
    client: TestClient, session: Session, changes: dict[str, Any]
) -> None:
    response = client.post("/jobs", json=SLEEP_JOB | changes)

    assert response.status_code == 422
    assert count_jobs(session) == 0


def test_the_same_job_and_key_returns_the_first_job(client: TestClient, session: Session) -> None:
    headers = {"Idempotency-Key": "abc"}

    first = client.post("/jobs", json=SLEEP_JOB, headers=headers)
    second = client.post("/jobs", json=SLEEP_JOB, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == first.json()
    assert count_jobs(session) == 1


@pytest.mark.parametrize("changes", [{"payload": {"seconds": 2}}, {"priority": 6}])
def test_a_different_job_with_the_same_key_is_a_409(
    client: TestClient, session: Session, changes: dict[str, Any]
) -> None:
    headers = {"Idempotency-Key": "abc"}
    client.post("/jobs", json=SLEEP_JOB, headers=headers)

    response = client.post("/jobs", json=SLEEP_JOB | changes, headers=headers)

    assert response.status_code == 409
    assert count_jobs(session) == 1


def test_without_a_key_every_request_is_a_new_job(client: TestClient, session: Session) -> None:
    client.post("/jobs", json=SLEEP_JOB)
    client.post("/jobs", json=SLEEP_JOB)

    assert count_jobs(session) == 2


def test_simultaneous_requests_with_the_same_key_create_one_job(
    database_url: str, session: Session
) -> None:
    requests = 10
    engine = make_engine(database_url)
    # Holds every thread until all of them are connected, so they really collide.
    barrier = Barrier(requests)

    def submit() -> tuple[UUID, bool]:
        with Session(engine) as own_session:
            own_session.connection()
            barrier.wait(timeout=10)
            job, created = submit_job(own_session, JobCreate(**SLEEP_JOB), "abc")
            return job.id, created

    with ThreadPoolExecutor(requests) as pool:
        futures = [pool.submit(submit) for _ in range(requests)]
        results = [future.result() for future in futures]
    engine.dispose()

    assert len({job_id for job_id, _ in results}) == 1
    assert [created for _, created in results].count(True) == 1
    assert count_jobs(session) == 1
