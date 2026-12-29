"""photos beside the videos: jobs, previews, rounds and presets of either medium

Only adds and relaxes. The lists here are those of the day and stay as they are. The app's own must keep to
them: Media and PhotoScale in backend/app/schemas_photo_values.py, and the scales that runner/tiles.py makes.
The formats and kinds of clean-up are inside photo_settings, which the database does not look into.

Revision ID: 0019
Revises: 0018
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

MEDIA = ("video", "photo")
WITH_MEDIA = ("jobs", "rounds", "clips", "previews", "presets")
LISTED = ("jobs", "rounds")
AREA_COLUMNS = ("area_x", "area_y", "area_w", "area_h")
JSON = sa.JSON(none_as_null=True)
FINISHED = sa.text("status = 'done' AND started_at IS NOT NULL AND output_bytes IS NOT NULL")

SCALED = "scale IS NOT NULL AND scale IN (2, 4)"
MADE = f"{SCALED} AND photo_settings IS NOT NULL"
AREA = (
    "area_x IS NOT NULL AND area_x >= 0 AND area_y IS NOT NULL AND area_y >= 0"
    " AND area_w IS NOT NULL AND area_w > 0 AND area_h IS NOT NULL AND area_h > 0"
)


def _shape(video: str, photo: str) -> str:
    return f"(media = 'video' AND {video}) OR (media = 'photo' AND {photo})"


SHAPES = {
    "jobs": _shape("height IS NOT NULL AND motion IS NOT NULL", MADE),
    "rounds": _shape("height IS NOT NULL AND motion IS NOT NULL", SCALED),
    "clips": _shape("start_s IS NOT NULL AND seconds IS NOT NULL", AREA),
    "previews": _shape(
        "start_s IS NOT NULL AND seconds IS NOT NULL AND duration_s IS NOT NULL"
        " AND motion IS NOT NULL",
        AREA,
    ),
    "preview_outputs": f"(height IS NOT NULL AND output_settings IS NOT NULL) OR ({MADE})",
    "presets": _shape(
        "height IS NOT NULL AND motion IS NOT NULL AND output_settings IS NOT NULL", MADE
    ),
}
ADDED = {
    "jobs": (("scale", sa.Integer()), ("photo_settings", JSON), ("pixels", sa.BigInteger())),
    "rounds": (("scale", sa.Integer()),),
    "clips": tuple((name, sa.Integer()) for name in AREA_COLUMNS),
    "previews": tuple((name, sa.Integer()) for name in AREA_COLUMNS),
    "preview_outputs": (("scale", sa.Integer()), ("photo_settings", JSON)),
    "presets": (("scale", sa.Integer()), ("photo_settings", JSON)),
}
# What only a video has. The type is for SQLite, which makes the table again.
RELAXED = {
    "jobs": (("height", sa.Integer()), ("motion", sa.String(16))),
    "rounds": (("height", sa.Integer()), ("motion", sa.String(16))),
    "clips": (("start_s", sa.Float()), ("seconds", sa.Integer())),
    "previews": (
        ("start_s", sa.Float()),
        ("seconds", sa.Integer()),
        ("duration_s", sa.Float()),
        ("motion", sa.String(16)),
    ),
    "preview_outputs": (("height", sa.Integer()), ("output_settings", sa.JSON())),
    "presets": (
        ("height", sa.Integer()),
        ("motion", sa.String(16)),
        ("output_settings", sa.JSON()),
    ),
}


def _finished_index(*columns: str) -> None:
    op.drop_index(op.f("ix_jobs_finished"), table_name="jobs")
    op.create_index(
        op.f("ix_jobs_finished"),
        "jobs",
        list(columns),
        postgresql_where=FINISHED,
        sqlite_where=FINISHED,
    )


def upgrade() -> None:
    for table, shape in SHAPES.items():
        with op.batch_alter_table(table) as changed:
            if table in WITH_MEDIA:
                changed.add_column(
                    sa.Column("media", sa.String(8), server_default="video", nullable=False)
                )
            for name, kind in ADDED[table]:
                changed.add_column(sa.Column(name, kind, nullable=True))
            for name, kind in RELAXED[table]:
                changed.alter_column(name, existing_type=kind, nullable=True)
            changed.create_check_constraint(op.f(f"ck_{table}_media_shape"), sa.text(shape))
    op.add_column("outputs", sa.Column("same_picture", sa.Boolean(), nullable=True))
    op.add_column("preferences", sa.Column("default_photo_preset", sa.String(36), nullable=True))
    # repositories.jobs: claim_next, for each medium
    for media in MEDIA:
        waiting = sa.text(f"status = 'queued' AND media = '{media}'")
        op.create_index(
            op.f(f"ix_jobs_waiting_{media}"),
            "jobs",
            ["position", "id"],
            postgresql_where=waiting,
            sqlite_where=waiting,
        )
    # repositories.jobs and repositories.rounds: page, for one medium
    for table in LISTED:
        op.create_index(op.f(f"ix_{table}_media_id"), table, ["media", "id"])
    # repositories.jobs: recent_times
    _finished_index("media", "id")


def downgrade() -> None:
    for table in WITH_MEDIA:
        found = sa.table(table, sa.column("media"))
        query = sa.select(sa.func.count()).select_from(found).where(found.c.media == "photo")
        if count := op.get_bind().scalar(query):
            raise RuntimeError(
                f"{table} has {count} photo rows, which version 0018 cannot hold: remove them first"
            )
    _finished_index("id")
    for table in LISTED:
        op.drop_index(op.f(f"ix_{table}_media_id"), table_name=table)
    for media in reversed(MEDIA):
        op.drop_index(op.f(f"ix_jobs_waiting_{media}"), table_name="jobs")
    op.drop_column("preferences", "default_photo_preset")
    op.drop_column("outputs", "same_picture")
    for table in reversed(SHAPES):
        with op.batch_alter_table(table) as changed:
            changed.drop_constraint(op.f(f"ck_{table}_media_shape"), type_="check")
            for name, kind in RELAXED[table]:
                changed.alter_column(name, existing_type=kind, nullable=False)
            for name, _ in reversed(ADDED[table]):
                changed.drop_column(name)
            if table in WITH_MEDIA:
                changed.drop_column("media")
