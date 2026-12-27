"""Queries on previews."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import Preview, PreviewOutput

LIVE = ("queued", "running")


def add(session: Session, preview: Preview) -> None:
    session.add(preview)


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Preview | None:
    """Index: uq_previews_public_id, then uq_preview_outputs_preview_id_position."""
    query = select(Preview).where(Preview.public_id == public_id)
    query = query.options(selectinload(Preview.outputs))
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def waiting_ids(session: Session) -> list[UUID]:
    """In the order they were asked for. Index: ix_previews_status_id."""
    query = select(Preview.public_id).where(Preview.status == "queued").order_by(Preview.id)
    return list(session.scalars(query))


def any_live_with(session: Session, engine: str) -> bool:
    """A preview with this model waits or is made. Index: ix_previews_status_id, then
    uq_preview_outputs_preview_id_position."""
    query = (
        select(PreviewOutput.id)
        .join(Preview, PreviewOutput.preview_id == Preview.id)
        .where(Preview.status.in_(LIVE), PreviewOutput.engine == engine)
    )
    return session.scalar(query.limit(1)) is not None


def claim(session: Session, public_id: UUID, now: datetime) -> bool:
    """Compare-and-set, so it is made once. Index: uq_previews_public_id."""
    result = session.execute(
        update(Preview)
        .where(Preview.public_id == public_id, Preview.status == "queued")
        .values(status="running", heartbeat_at=now)
    )
    return result.rowcount == 1


def renew(session: Session, key: int, now: datetime) -> bool:
    """False when it was cancelled. Index: pk_previews."""
    result = session.execute(
        update(Preview)
        .where(Preview.id == key, Preview.status == "running")
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def set_frame_rate(session: Session, key: int, frame_rate: float) -> None:
    """Index: pk_previews."""
    session.execute(update(Preview).where(Preview.id == key).values(frame_rate=frame_rate))


def close(session: Session, key: int, status: str, note: str | None) -> bool:
    """False when it was cancelled, which it then stays. Index: pk_previews."""
    result = session.execute(
        update(Preview)
        .where(Preview.id == key, Preview.status == "running")
        .values(status=status, note=note, heartbeat_at=None)
    )
    return result.rowcount == 1


def set_output(session: Session, key: int, **values: str | float | None) -> None:
    """One of a cancelled preview stays cancelled. Index: pk_preview_outputs."""
    session.execute(
        update(PreviewOutput)
        .where(PreviewOutput.id == key, PreviewOutput.status != "cancelled")
        .values(**values)
    )


def requeue_stale(session: Session, stale_before: datetime) -> None:
    """Index: ix_previews_status_id."""
    session.execute(
        update(Preview)
        .where(
            Preview.status == "running",
            or_(Preview.heartbeat_at.is_(None), Preview.heartbeat_at < stale_before),
        )
        .values(status="queued", heartbeat_at=None)
        .execution_options(synchronize_session=False)
    )


def newest_first(session: Session) -> list:
    """(public id, status, created) of all: a week of them at most. Index: pk_previews."""
    query = select(Preview.public_id, Preview.status, Preview.created_at)
    return list(session.execute(query.order_by(Preview.id.desc())))


def remove(session: Session, public_ids: list[UUID]) -> None:
    """With their outputs. Index: uq_previews_public_id."""
    session.execute(delete(Preview).where(Preview.public_id.in_(public_ids)))
