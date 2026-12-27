"""leases on running work, and why a round failed

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

LEASED = ("jobs", "rounds", "task_runs")


def upgrade() -> None:
    # No index: the sweep finds running work by status (ix_jobs_status_id, ix_rounds_status_id,
    # ix_rounds_grade_status_id), and few rows are running. Nullable without a default, so no table is rewritten.
    for table in LEASED:
        op.add_column(table, sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rounds", sa.Column("error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("rounds", "error")
    for table in reversed(LEASED):
        op.drop_column(table, "heartbeat_at")
