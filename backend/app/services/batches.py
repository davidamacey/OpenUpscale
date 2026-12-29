"""Batches: the videos that were queued together."""

from __future__ import annotations

from typing import get_args
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas
from app.models import Batch, utcnow
from app.repositories import batches as repo
from app.services.errors import NotFound
from app.services.wire import aware


def to_wire(session: Session, rows: list[Batch]) -> list[schemas.Batch]:
    keys = [row.id for row in rows]
    counts, media = repo.counts(session, keys), repo.media(session, keys)
    return [
        schemas.Batch(
            id=row.public_id,
            label=row.label,
            media=media[row.id],
            created_at=aware(row.created_at),
            **{name: counts[row.id].get(name, 0) for name in get_args(schemas.JobStatus)},
        )
        for row in rows
    ]


def page(session: Session, asked: schemas.BatchQuery) -> schemas.Page[schemas.Batch]:
    rows = repo.page(session, asked.cursor, asked.limit + 1, asked.active)
    items = to_wire(session, rows[: asked.limit])
    more = len(rows) > asked.limit
    return schemas.Page[schemas.Batch](items=items, next_cursor=str(items[-1].id) if more else None)


def cancel(session: Session, batch_id: UUID) -> schemas.Batch:
    batch = repo.get(session, batch_id)
    if batch is None:
        raise NotFound("no such batch")
    repo.cancel(session, batch.id, utcnow())
    session.commit()
    return to_wire(session, [batch])[0]
