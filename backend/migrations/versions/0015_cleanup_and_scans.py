"""clean-up around the model, and what was measured of a video to suggest settings

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
TABLES = ("jobs", "presets", "preview_outputs")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("cleanup", sa.JSON(), server_default="[]", nullable=False))
    op.create_table(
        "media_scans",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("root", sa.String(32), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mtime_ns", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("found", sa.JSON(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_scans")),
        # repositories.scans: get
        sa.UniqueConstraint("root", "path", name=op.f("uq_media_scans_root_path")),
    )
    # repositories.scans: claim_next, any_waiting, requeue_stale
    op.create_index(op.f("ix_media_scans_status_id"), "media_scans", ["status", "id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_media_scans_status_id"), table_name="media_scans")
    op.drop_table("media_scans")
    for table in reversed(TABLES):
        op.drop_column(table, "cleanup")
