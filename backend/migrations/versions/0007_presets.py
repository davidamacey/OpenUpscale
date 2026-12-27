"""presets that people save, and the preset a job was queued with

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "presets",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("engine", sa.String(32), nullable=True),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("motion", sa.String(16), nullable=False),
        sa.Column("output_settings", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_presets")),
        # repositories.presets: get
        sa.UniqueConstraint("public_id", name=op.f("uq_presets_public_id")),
        # repositories.presets: listing
        sa.UniqueConstraint("name", name=op.f("uq_presets_name")),
    )
    op.add_column("jobs", sa.Column("preset", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "preset")
    op.drop_table("presets")
