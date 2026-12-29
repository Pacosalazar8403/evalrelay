"""The database tables."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, MetaData, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class JobStatus(StrEnum):
    """Where a job is in its life."""

    QUEUED = "queued"
    RUNNING = "running"
    CANCELING = "canceling"
    COMPLETED = "completed"
    # An error that a retry wouldn't fix.
    FAILED = "failed"
    # Kept failing until it ran out of attempts.
    DEAD = "dead"
    CANCELED = "canceled"


class Base(DeclarativeBase):
    # Fixed names, so a later migration can refer to any constraint.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Job(Base):
    """One evaluation to run. This table is also the queue."""

    __tablename__ = "jobs"

    # UUIDv7 starts with a timestamp, so ordering by id is ordering by age.
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.uuidv7())
    job_type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, server_default=JobStatus.QUEUED)
    # Higher runs first.
    priority: Mapped[int] = mapped_column(server_default=text("0"))
    # What the job found. A regression is a result, not an error.
    # none_as_null stores None as NULL instead of the JSON value null.
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    # The worker that took the job, and when.
    worker_id: Mapped[UUID | None]
    started_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'canceling', "
            "'completed', 'failed', 'dead', 'canceled')",
            name="status",
        ),
        CheckConstraint(
            "(finished_at IS NOT NULL) = (status IN ('completed', 'failed', 'dead', 'canceled'))",
            name="finished_at",
        ),
        # Finds the next job. Finished jobs aren't in it, so it stays small.
        Index(
            "ix_jobs_queue",
            text("priority DESC"),
            "created_at",
            postgresql_where=text("status = 'queued'"),
        ),
    )
