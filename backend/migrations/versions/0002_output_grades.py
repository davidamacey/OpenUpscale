"""AI grades of round outputs

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    # Rounds made before this were never graded. A constant default does not rewrite the table.
    op.add_column(
        "rounds", sa.Column("grade_status", sa.String(16), server_default="off", nullable=False)
    )
    # repositories.grades: waiting_ids, requeue_running
    op.create_index(op.f("ix_rounds_grade_status_id"), "rounds", ["grade_status", "id"])
    op.create_table(
        "output_grades",
        sa.Column("id", KEY, sa.Identity(always=True), nullable=False),
        sa.Column("output_id", KEY, nullable=False),
        sa.Column("version", sa.String(16), nullable=False),
        sa.Column("grade", sa.Float(), nullable=True),
        sa.Column("flags", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["output_id"], ["outputs.id"], name=op.f("fk_output_grades_output_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_output_grades")),
        # repositories.grades: of_round_query, judged_query; also one grade per output and version
        sa.UniqueConstraint(
            "output_id", "version", name=op.f("uq_output_grades_output_id_version")
        ),
    )


def downgrade() -> None:
    op.drop_table("output_grades")
    op.drop_index(op.f("ix_rounds_grade_status_id"), table_name="rounds")
    op.drop_column("rounds", "grade_status")
