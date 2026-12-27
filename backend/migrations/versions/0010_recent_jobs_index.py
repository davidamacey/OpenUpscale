"""an index for the finished jobs that time estimates read

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

FINISHED = sa.text("status = 'done' AND started_at IS NOT NULL AND output_bytes IS NOT NULL")


def upgrade() -> None:
    op.create_index(
        op.f("ix_jobs_finished"), "jobs", ["id"], postgresql_where=FINISHED, sqlite_where=FINISHED
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_jobs_finished"), table_name="jobs")
