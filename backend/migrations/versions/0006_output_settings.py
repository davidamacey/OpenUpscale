"""how a job's file is written, why it ended as it did, and what the worker can encode

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# What every earlier job was written with.
BEFORE = (
    '{"codec": "hevc", "quality": "balanced", "bit_depth": 8, "container": "mkv", "audio": "copy"}'
)


def upgrade() -> None:
    # A constant default does not rewrite the table.
    op.add_column(
        "jobs", sa.Column("output_settings", sa.JSON(), server_default=BEFORE, nullable=False)
    )
    op.add_column("jobs", sa.Column("note", sa.Text(), nullable=True))
    op.add_column("worker_state", sa.Column("encoders", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("worker_state", "encoders")
    op.drop_column("jobs", "note")
    op.drop_column("jobs", "output_settings")
