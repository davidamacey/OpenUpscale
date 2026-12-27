"""the original excerpt beside a clip's versions

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # "queued" for the clips of earlier rounds too: the worker's sweep makes theirs. A constant default does not
    # rewrite the table.
    op.add_column(
        "clips",
        sa.Column("original_status", sa.String(16), server_default="queued", nullable=False),
    )
    # repositories.rounds: waiting_originals
    op.create_index(
        op.f("ix_clips_original_queued"),
        "clips",
        ["round_id"],
        postgresql_where=sa.text("original_status = 'queued'"),
        sqlite_where=sa.text("original_status = 'queued'"),
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_clips_original_queued"), table_name="clips")
    op.drop_column("clips", "original_status")
