"""the shape of the picture, for files that have it wrong

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TABLES = ("jobs", "presets", "preview_outputs")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table, sa.Column("aspect", sa.String(8), server_default="source", nullable=False)
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_column(table, "aspect")
