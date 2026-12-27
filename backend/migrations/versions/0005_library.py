"""the index of the media folders, and search in it, in rounds and in jobs

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
# Existing tables that are searched: repositories.rounds.page_query and repositories.jobs.page_query.
SEARCHED = (("rounds", "search"), ("jobs", "path"))


def _trigram_index(table: str, column: str) -> None:
    """Finds a word anywhere in the text. https://www.postgresql.org/docs/18/pgtrgm.html#PGTRGM-INDEX"""
    op.create_index(
        op.f(f"ix_{table}_{column}_trgm"),
        table,
        [column],
        postgresql_using="gin",
        postgresql_ops={column: "gin_trgm_ops"},
    )


def upgrade() -> None:
    postgresql = op.get_bind().dialect.name == "postgresql"
    if postgresql:
        # Trusted: the owner of the database may add it.
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column("rounds", sa.Column("search", sa.Text(), server_default="", nullable=False))
    joined = "string_agg(path, ' ')" if postgresql else "group_concat(path, ' ')"
    op.execute(
        "UPDATE rounds SET search = name || ' ' || coalesce("
        f"(SELECT {joined} FROM clips WHERE clips.round_id = rounds.id), '')"
    )
    op.create_table(
        "media_files",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("root", sa.String(32), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mtime_ns", sa.BigInteger(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("upscaled", sa.Boolean(), nullable=False),
        sa.Column("show", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("season", sa.Integer(), nullable=True),
        sa.Column("episode", sa.Integer(), nullable=True),
        sa.Column("search", sa.Text(), nullable=False),
        sa.Column("sort", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_files")),
        # repositories.library: position
        sa.UniqueConstraint("public_id", name=op.f("uq_media_files_public_id")),
        # repositories.library: known, save, was_upscaled
        sa.UniqueConstraint("root", "path", name=op.f("uq_media_files_root_path")),
    )
    # repositories.library: page_query
    op.create_index(op.f("ix_media_files_sort_id"), "media_files", ["sort", "id"])
    op.create_index(
        op.f("ix_media_files_upscaled"),
        "media_files",
        ["sort", "id"],
        postgresql_where=sa.text("upscaled"),
        sqlite_where=sa.text("upscaled"),
    )
    for table, column in (("media_files", "search"), *SEARCHED):
        _trigram_index(table, column)


def downgrade() -> None:
    for table, column in reversed(SEARCHED):
        op.drop_index(op.f(f"ix_{table}_{column}_trgm"), table_name=table)
    op.drop_column("rounds", "search")
    # The extension stays: dropping it could take away what others use.
    op.drop_table("media_files")
