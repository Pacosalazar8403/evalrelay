"""add worker columns"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("worker_id", sa.Uuid(), nullable=True))
    op.add_column("jobs", sa.Column("started_at", TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "started_at")
    op.drop_column("jobs", "worker_id")
