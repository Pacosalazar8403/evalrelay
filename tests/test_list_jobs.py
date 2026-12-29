"""Tests for listing jobs."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from evalrelay.models import Job, JobStatus


def add_jobs(session: Session, count: int, status: JobStatus = JobStatus.QUEUED) -> list[str]:
    """Save some jobs and return their ids, oldest first."""
    ids = []
    for _ in range(count):
        job = Job(job_type="demo", payload={}, status=status)
        session.add(job)
        session.commit()
        ids.append(str(job.id))
    return ids


def test_no_jobs(client: TestClient) -> None:
    assert client.get("/jobs").json() == {"jobs": [], "next_before": None}


def test_the_newest_job_comes_first(client: TestClient, session: Session) -> None:
    ids = add_jobs(session, 3)

    listed = client.get("/jobs").json()["jobs"]

    assert [job["id"] for job in listed] == ids[::-1]


def test_the_status_filter(client: TestClient, session: Session) -> None:
    add_jobs(session, 2)
    running = add_jobs(session, 1, JobStatus.RUNNING)

    listed = client.get("/jobs", params={"status": "running"}).json()["jobs"]

    assert [job["id"] for job in listed] == running


def test_paging_shows_every_job_once_even_if_new_ones_arrive(
    client: TestClient, session: Session
) -> None:
    ids = add_jobs(session, 4)

    first = client.get("/jobs", params={"limit": 2}).json()
    add_jobs(session, 1)
    second = client.get("/jobs", params={"limit": 2, "before": first["next_before"]}).json()

    assert [job["id"] for job in first["jobs"] + second["jobs"]] == ids[::-1]
    assert second["next_before"] is None


@pytest.mark.parametrize(
    "params", [{"status": "banana"}, {"limit": 0}, {"limit": 101}, {"before": "banana"}]
)
def test_bad_filters_are_rejected(client: TestClient, params: dict[str, str]) -> None:
    assert client.get("/jobs", params=params).status_code == 422
