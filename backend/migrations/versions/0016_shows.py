"""an index to find a whole show or season

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # repositories.library: videos_of
    op.create_index(
        op.f("ix_media_files_root_show_season"), "media_files", ["root", "show", "season"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_media_files_root_show_season"), table_name="media_files")
