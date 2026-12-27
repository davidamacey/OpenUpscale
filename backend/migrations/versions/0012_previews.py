"""previews: a few seconds with the settings of a job

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "previews",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("root", sa.String(32), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("start_s", sa.Float(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=False),
        sa.Column("motion", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("frame_rate", sa.Float(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_previews")),
        # repositories.previews: get, claim, renew, close
        sa.UniqueConstraint("public_id", name=op.f("uq_previews_public_id")),
    )
    # repositories.previews: waiting_ids, requeue_stale, any_live_with
    op.create_index(op.f("ix_previews_status_id"), "previews", ["status", "id"])
    op.create_table(
        "preview_outputs",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("preview_id", KEY, nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("preset", sa.String(120), nullable=False),
        sa.Column("engine", sa.String(32), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("output_settings", sa.JSON(), nullable=False),
        sa.Column("finished", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("seconds_taken", sa.Float(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_preview_outputs")),
        sa.UniqueConstraint("public_id", name=op.f("uq_preview_outputs_public_id")),
        # repositories.previews: get
        sa.UniqueConstraint(
            "preview_id", "position", name=op.f("uq_preview_outputs_preview_id_position")
        ),
        sa.ForeignKeyConstraint(
            ["preview_id"],
            ["previews.id"],
            name=op.f("fk_preview_outputs_preview_id"),
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("preview_outputs")
    op.drop_index(op.f("ix_previews_status_id"), table_name="previews")
    op.drop_table("previews")
