"""one worker for each graphics card, and jobs for one card

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

# jobs has it already.
TAKEN = ("rounds", "outputs", "previews", "task_runs")
MEMORY = sa.table("preferences", sa.column("min_free_gpu_mb", sa.Integer()))


def _memory_default(value: str) -> None:
    with op.batch_alter_table("preferences") as preferences:
        preferences.alter_column(
            "min_free_gpu_mb", existing_type=sa.Integer(), server_default=value
        )


def upgrade() -> None:
    for table in TAKEN:
        op.add_column(table, sa.Column("worker", sa.String(32), nullable=True))
    op.add_column("outputs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("card", sa.Integer(), nullable=True))
    # Only what the one worker said last, under a name that no worker has now. Each says it again at its start.
    op.execute("DELETE FROM worker_state")
    with op.batch_alter_table("worker_state") as state:
        state.drop_column("gpus")
        state.add_column(sa.Column("card", sa.Integer(), nullable=False))
        state.add_column(sa.Column("gpu", sa.JSON(), nullable=True))
        state.add_column(
            sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        state.add_column(sa.Column("busy", sa.Boolean(), server_default=sa.false(), nullable=False))
        state.add_column(sa.Column("hold", sa.Text(), nullable=True))
    _memory_default("5120")
    # 0 did not look at the memory. A card that is too full is now always waited for.
    op.execute(MEMORY.update().where(MEMORY.c.min_free_gpu_mb < 1024).values(min_free_gpu_mb=5120))


def downgrade() -> None:
    _memory_default("0")
    op.execute("DELETE FROM worker_state")
    with op.batch_alter_table("worker_state") as state:
        for name in ("hold", "busy", "enabled", "gpu", "card"):
            state.drop_column(name)
        state.add_column(sa.Column("gpus", sa.JSON(), nullable=False))
    op.drop_column("jobs", "card")
    op.drop_column("outputs", "heartbeat_at")
    for table in reversed(TAKEN):
        op.drop_column(table, "worker")
