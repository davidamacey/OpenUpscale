"""a queue with an order, batches, progress and a pause

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
WAITING = sa.text("status = 'queued'")
COLUMNS = (
    ("worker", sa.String(32)),
    ("stage", sa.String(16)),
    ("frames_done", sa.Integer()),
    ("frames_total", sa.Integer()),
    ("fps", sa.Float()),
    ("started_at", sa.DateTime(timezone=True)),
    ("finished_at", sa.DateTime(timezone=True)),
    ("output_bytes", sa.BigInteger()),
)


def upgrade() -> None:
    op.create_table(
        "batches",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("public_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_batches")),
        # repositories.batches: get, page
        sa.UniqueConstraint("public_id", name=op.f("uq_batches_public_id")),
    )
    preferences = op.create_table(
        "preferences",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("queue_paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("min_free_disk_gb", sa.Integer(), server_default="10", nullable=False),
        sa.Column("min_free_gpu_mb", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_preferences")),
        sa.CheckConstraint("id = 1", name=op.f("ck_preferences_one_row")),
    )
    op.bulk_insert(preferences, [{"id": 1}])
    with op.batch_alter_table("jobs") as jobs:
        jobs.add_column(sa.Column("position", sa.Integer(), server_default="0", nullable=False))
        jobs.add_column(sa.Column("batch_id", KEY, nullable=True))
        for name, kind in COLUMNS:
            jobs.add_column(sa.Column(name, kind, nullable=True))
        jobs.create_foreign_key(op.f("fk_jobs_batch_id"), "batches", ["batch_id"], ["id"])
    # repositories.jobs: claim_next, first_position, waiting, page
    op.create_index(
        op.f("ix_jobs_waiting"),
        "jobs",
        ["position", "id"],
        postgresql_where=WAITING,
        sqlite_where=WAITING,
    )
    # repositories.batches: counts, cancel, page
    op.create_index(op.f("ix_jobs_batch_id_status"), "jobs", ["batch_id", "status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_jobs_batch_id_status"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_waiting"), table_name="jobs")
    with op.batch_alter_table("jobs") as jobs:
        jobs.drop_constraint(op.f("fk_jobs_batch_id"), type_="foreignkey")
        for name, _ in reversed(COLUMNS):
            jobs.drop_column(name)
        jobs.drop_column("batch_id")
        jobs.drop_column("position")
    op.drop_table("preferences")
    op.drop_table("batches")
