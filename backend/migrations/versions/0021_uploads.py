"""photos and videos that people upload

A set is what was chosen together. The files themselves are in the upload folder (UPLOAD_DIR): the way back leaves
them there.

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "upload_sets",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("media", sa.String(8), server_default="video", nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("folder", sa.String(32), nullable=False),
        sa.Column("files", sa.Integer(), server_default="0", nullable=False),
        sa.Column("bytes", sa.BigInteger(), server_default="0", nullable=False),
        _time("created_at"),
        _time("last_used_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_upload_sets")),
        sa.UniqueConstraint("public_id", name=op.f("uq_upload_sets_public_id")),
        sa.UniqueConstraint("folder", name=op.f("uq_upload_sets_folder")),
    )
    # repositories.uploads: page
    op.create_index(op.f("ix_upload_sets_media_id"), "upload_sets", ["media", "id"])
    op.create_table(
        "upload_files",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("set_id", KEY, nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("original", sa.Text(), nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column("modified_ms", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        _time("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_upload_files")),
        sa.UniqueConstraint("public_id", name=op.f("uq_upload_files_public_id")),
        # repositories.uploads: taken_paths
        sa.UniqueConstraint("set_id", "path", name=op.f("uq_upload_files_set_id_path")),
        sa.ForeignKeyConstraint(
            ["set_id"],
            ["upload_sets.id"],
            name=op.f("fk_upload_files_set_id"),
            ondelete="CASCADE",
        ),
    )
    # repositories.uploads: files and counts
    op.create_index(op.f("ix_upload_files_set_id_id"), "upload_files", ["set_id", "id"])
    # repositories.uploads: receiving, claim_checks and requeue_stale
    op.create_index(op.f("ix_upload_files_status_id"), "upload_files", ["status", "id"])


def downgrade() -> None:
    op.drop_table("upload_files")
    op.drop_table("upload_sets")
