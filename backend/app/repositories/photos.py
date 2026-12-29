"""Queries on what waits to be made of photos: the lane of a card takes previews, versions of blind rounds and jobs
(worker/photos.py), several at a time. A row that is taken here is given back like every other (lease.py)."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Select,
    case,
    cast,
    func,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.orm import Session, contains_eager

from app.models import Clip, Job, Output, Preview, PreviewOutput, Round, Shared
from app.schemas_photo_values import Area

CLEAN = Job.photo_settings["clean"].as_string()


def add_jobs(session: Session, rows: list[dict]) -> None:
    """Many rows in few statements: https://docs.sqlalchemy.org/en/20/orm/queryguide/dml.html"""
    session.execute(insert(Job), rows)


def waiting_previews_query(limit: int) -> Select:
    query = select(Preview).where(Preview.status == "queued", Preview.media == "photo")
    return query.order_by(Preview.id).limit(limit)


def claim_previews(session: Session, worker: str, now: datetime, limit: int) -> list[UUID]:
    """Index: ix_previews_status_id."""
    return _claimed(session, Preview, waiting_previews_query(limit), worker, now)


def waiting_outputs_query(limit: int) -> Select:
    query = (
        select(Output)
        .join(Clip, Output.clip_id == Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(Round.status == "rendering", Round.media == "photo", Output.status == "queued")
    )
    return query.order_by(Round.id, Clip.position, Output.label).limit(limit)


def claim_outputs(session: Session, worker: str, now: datetime, limit: int) -> list[UUID]:
    """Versions of blind rounds. Index: ix_rounds_status_id, uq_clips_round_id_position,
    uq_outputs_clip_id_label."""
    return _claimed(session, Output, waiting_outputs_query(limit), worker, now)


def waiting_jobs_query(card: int, limit: int) -> Select:
    query = select(Job).where(
        Job.status == "queued", Job.media == "photo", or_(Job.card.is_(None), Job.card == card)
    )
    return query.order_by(Job.position, Job.id).limit(limit)


def claim_jobs(session: Session, worker: str, card: int, now: datetime, limit: int) -> list[UUID]:
    """The next of the queue. Index: ix_jobs_waiting_photo."""
    return _claimed(session, Job, waiting_jobs_query(card, limit), worker, now)


def _claimed(
    session: Session, table: type[Shared], query: Select, worker: str, now: datetime
) -> list[UUID]:
    rows = list(session.scalars(query.with_for_update(skip_locked=True, of=table)))
    for row in rows:
        row.status, row.worker, row.heartbeat_at = "running", worker, now
    return [row.public_id for row in rows]


def previews(session: Session, public_ids: Collection[UUID]) -> list[Preview]:
    """With their outputs. Index: uq_previews_public_id, then uq_preview_outputs_preview_id_position."""
    query = (
        select(Preview)
        .join(Preview.outputs)
        .options(contains_eager(Preview.outputs))
        .where(Preview.public_id.in_(public_ids))
        .order_by(Preview.id, PreviewOutput.position)
    )
    return list(session.scalars(query).unique())


def outputs(session: Session, public_ids: Collection[UUID]) -> list[tuple[Round, Clip, Output]]:
    """Index: uq_outputs_public_id."""
    query = (
        select(Round, Clip, Output)
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .where(Output.public_id.in_(public_ids))
        .order_by(Round.id, Clip.position, Output.label)
    )
    return [tuple(row) for row in session.execute(query)]


def jobs(session: Session, public_ids: Collection[UUID]) -> list[Job]:
    """Index: uq_jobs_public_id."""
    query = select(Job).where(Job.public_id.in_(public_ids)).order_by(Job.position, Job.id)
    return list(session.scalars(query))


def renew(
    session: Session, table: type[Shared], public_ids: Collection[UUID], worker: str, now: datetime
) -> None:
    """Those that are still this worker's: the others were cancelled or taken over. Index: the public id's."""
    session.execute(
        update(table)
        .where(table.public_id.in_(public_ids), table.status == "running", table.worker == worker)
        .values(heartbeat_at=now)
        .execution_options(synchronize_session=False)
    )


def any_waiting(session: Session, card: int | None) -> bool:
    """A preview, a version of a round, or a job for this card; None: not the jobs. Indexes: as the claims."""
    asked = [waiting_previews_query(1), waiting_outputs_query(1)]
    if card is not None:
        asked.append(waiting_jobs_query(card, 1))
    return any(session.scalar(query) is not None for query in asked)


def waiting_original(session: Session) -> tuple[UUID, Clip] | None:
    """(round, clip) of a photo whose original is still to be drawn. Index: ix_clips_original_queued, then
    pk_rounds."""
    row = session.execute(
        select(Round.public_id, Clip)
        .join(Round, Clip.round_id == Round.id)
        .where(
            Clip.original_status == "queued",
            Clip.media == "photo",
            Round.status.in_(("rendering", "ready", "scored")),
        )
        .order_by(Clip.id)
        .limit(1)
    ).first()
    return tuple(row) if row else None


def any_running(session: Session) -> bool:
    """A photo is on a card. Index: ix_jobs_status_id."""
    query = select(Job.id).where(Job.status == "running", Job.media == "photo").limit(1)
    return session.scalar(query) is not None


def _overlaps(area: Area) -> ColumnElement[bool]:
    return (
        (Clip.area_x < area.x + area.w)
        & (Clip.area_x + Clip.area_w > area.x)
        & (Clip.area_y < area.y + area.h)
        & (Clip.area_y + Clip.area_h > area.y)
    )


def unscored(session: Session, area: Area | None) -> list[tuple[str, str]]:
    """(root, path) of the photos of which some of this area is in a round that is or will be judged blind; None: any
    part of them. Index: ix_rounds_status_id, then uq_clips_round_id_position."""
    query = (
        select(Clip.root, Clip.path)
        .distinct()
        .join(Round, Clip.round_id == Round.id)
        .where(Round.status.in_(("rendering", "ready")), Round.media == "photo")
    )
    if area:
        query = query.where(_overlaps(area))
    return [tuple(row) for row in session.execute(query)]


def recent(session: Session, limit: int) -> list:
    """The last finished photos, newest first, with what their time and size depend on. Index: ix_jobs_finished."""
    query = (
        select(
            Job.engine,
            Job.scale,
            CLEAN.label("clean"),
            Job.photo_settings,
            Job.target,
            Job.pixels,
            Job.output_bytes,
            Job.worker,
            Job.started_at,
            Job.finished_at,
        )
        .where(
            Job.media == "photo",
            Job.status == "done",
            Job.started_at.is_not(None),
            Job.output_bytes.is_not(None),
        )
        .order_by(Job.id.desc())
    )
    return list(session.execute(query.limit(limit)))


def waiting_by_recipe(session: Session) -> list:
    """(model, scale, clean-up, pixels of the photos waiting, how many of them have not been read). Index:
    ix_jobs_status_id."""
    query = select(
        Job.engine,
        Job.scale,
        CLEAN,
        cast(func.coalesce(func.sum(Job.pixels), 0), BigInteger),
        func.sum(case((Job.pixels.is_(None), 1), else_=0)),
    ).where(Job.status == "queued", Job.media == "photo")
    return [tuple(row) for row in session.execute(query.group_by(Job.engine, Job.scale, CLEAN))]
