"""What the API accepts and returns."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SleepPayload(BaseModel):
    """Settings for a sleep job, which only waits. It's for testing the queue."""

    model_config = ConfigDict(extra="forbid")

    seconds: float = Field(ge=0, le=300, allow_inf_nan=False)


class JobCreate(BaseModel):
    """A job to run. A bad payload is rejected here, before it reaches a worker."""

    model_config = ConfigDict(extra="forbid")

    job_type: Literal["sleep"]
    payload: SleepPayload
    priority: int = Field(default=0, ge=0, le=100, description="Higher runs first.")


class JobRead(BaseModel):
    """A job as the API shows it."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_type: str
    payload: dict[str, Any]
    priority: int
    status: str
    result: dict[str, Any] | None
    error: str | None
    worker_id: UUID | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobList(BaseModel):
    """One page of jobs, newest first."""

    jobs: list[JobRead]
    next_before: UUID | None = Field(
        description="Send this as `before` to get the next page. Null on the last page."
    )
