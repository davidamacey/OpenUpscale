"""initial tables

Revision ID: 0001
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
LIVE = sa.text("status IN ('queued', 'running')")


def _id() -> sa.Column:
    return sa.Column("id", KEY, sa.Identity(always=True), nullable=False)


def _public_id() -> sa.Column:
    return sa.Column("public_id", sa.Uuid(), nullable=False)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def _keys(table: str, *, public: bool = False) -> list:
    keys = [sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}"))]
    if public:
        keys.append(sa.UniqueConstraint("public_id", name=op.f(f"uq_{table}_public_id")))
    return keys


def upgrade() -> None:
    op.create_table(
        "rounds",
        _id(),
        _public_id(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("held_out", sa.Boolean(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("motion", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        _created_at(),
        *_keys("rounds", public=True),
    )
    # repositories.rounds: rendering_ids, requeue_running_outputs, results_query
    op.create_index(op.f("ix_rounds_status_id"), "rounds", ["status", "id"])
    op.create_table(
        "clips",
        _id(),
        _public_id(),
        sa.Column("round_id", KEY, nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("root", sa.String(32), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("start_s", sa.Float(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("frame_rate", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["round_id"], ["rounds.id"], name=op.f("fk_clips_round_id")),
        # repositories.rounds.get: the clips of a round, in order
        sa.UniqueConstraint("round_id", "position", name=op.f("uq_clips_round_id_position")),
        *_keys("clips", public=True),
    )
    op.create_table(
        "outputs",
        _id(),
        _public_id(),
        sa.Column("clip_id", KEY, nullable=False),
        sa.Column("label", sa.String(2), nullable=False),
        sa.Column("engine", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("severe", sa.Boolean(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(["clip_id"], ["clips.id"], name=op.f("fk_outputs_clip_id")),
        # repositories.rounds.get: the outputs of a clip, by label
        sa.UniqueConstraint("clip_id", "label", name=op.f("uq_outputs_clip_id_label")),
        *_keys("outputs", public=True),
    )
    op.create_table(
        "jobs",
        _id(),
        _public_id(),
        sa.Column("root", sa.String(32), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("engine", sa.String(32), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("motion", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("log", sa.Text(), nullable=False),
        _created_at(),
        *_keys("jobs", public=True),
    )
    # repositories.jobs: requeue_running, queued_ids
    op.create_index(op.f("ix_jobs_status_id"), "jobs", ["status", "id"])
    # repositories.jobs.live_by_targets; also stops two live jobs writing one file
    op.create_index(
        op.f("uq_jobs_live_target"),
        "jobs",
        ["target"],
        unique=True,
        postgresql_where=LIVE,
        sqlite_where=LIVE,
    )
    op.create_table(
        "profiles",
        _id(),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("engine", sa.String(32), nullable=False),
        sa.Column("round_id", KEY, nullable=True),
        sa.ForeignKeyConstraint(["round_id"], ["rounds.id"], name=op.f("fk_profiles_round_id")),
        sa.UniqueConstraint("source_kind", name=op.f("uq_profiles_source_kind")),
        *_keys("profiles"),
    )
    op.create_index(op.f("ix_profiles_round_id"), "profiles", ["round_id"])
    op.create_table(
        "task_runs",
        _id(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("log", sa.Text(), nullable=False),
        sa.UniqueConstraint("kind", name=op.f("uq_task_runs_kind")),
        *_keys("task_runs"),
    )
    op.create_table(
        "worker_state",
        _id(),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("gpus", sa.JSON(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", name=op.f("uq_worker_state_name")),
        *_keys("worker_state"),
    )


def downgrade() -> None:
    for table in (
        "worker_state",
        "task_runs",
        "profiles",
        "jobs",
        "outputs",
        "clips",
        "rounds",
    ):
        op.drop_table(table)
