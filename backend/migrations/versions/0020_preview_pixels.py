"""how large the photo of a preview is

For the estimate of the whole: the area says nothing of it. NULL for a video.

Revision ID: 0020
Revises: 0019
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("previews", sa.Column("pixels", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("previews", "pixels")
