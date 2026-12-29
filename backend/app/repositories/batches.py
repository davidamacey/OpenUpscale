"""Queries on batches: what was queued together."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Row, func, select, update
from sqlalchemy.orm import Session

from app.models import Batch, Job
from app.repositories.jobs import LIVE

# A batch is made with its jobs. One left without any (a hand edit of the database) has nothing to show, and must
# not break the list of the others.
HAS_JOBS = select(Job.id).where(Job.batch_id == Batch.id).exists()


def add(session: Session, batch: Batch) -> None:
    session.add(batch)


def get(session: Session, public_id: UUID) -> Batch | None:
    """One that has jobs. Index: uq_batches_public_id, ix_jobs_batch_id_status."""
    return session.scalar(select(Batch).where(Batch.public_id == public_id, HAS_JOBS))


def page(session: Session, cursor: UUID | None, limit: int, active: bool) -> list[Batch]:
    """Newest first. Index: pk_batches, uq_batches_public_id for the cursor; for the active ones
    ix_jobs_status_id, ix_jobs_batch_id_status."""
    query = select(Batch).where(HAS_JOBS)
    if active:
        query = query.where(Batch.id.in_(select(Job.batch_id).where(Job.status.in_(LIVE))))
    if cursor:
        after = select(Batch.id).where(Batch.public_id == cursor).scalar_subquery()
        query = query.where(Batch.id < after)
    return list(session.scalars(query.order_by(Batch.id.desc()).limit(limit)))


def counts(session: Session, keys: list[int]) -> dict[int, dict[str, int]]:
    """Jobs by status, for each batch. Index: ix_jobs_batch_id_status."""
    query = (
        select(Job.batch_id, Job.status, func.count())
        .where(Job.batch_id.in_(keys))
        .group_by(Job.batch_id, Job.status)
    )
    found: dict[int, dict[str, int]] = {key: {} for key in keys}
    for key, status, number in session.execute(query):
        found[key][status] = number
    return found


def media(session: Session, keys: list[int]) -> dict[int, str]:
    """What each batch is of: a batch is made with its jobs, which are all of one medium. Index: pk_batches, then
    ix_jobs_batch_id_status for one job of each."""
    of_one = select(Job.media).where(Job.batch_id == Batch.id).limit(1).scalar_subquery()
    query = select(Batch.id, of_one).where(Batch.id.in_(keys))
    return {key: found for key, found in session.execute(query)}


def results(session: Session, key: int) -> Sequence[Row]:
    """(media, root, path, target) of its finished jobs. Index: ix_jobs_batch_id_status."""
    query = select(Job.media, Job.root, Job.path, Job.target)
    return session.execute(
        query.where(Job.batch_id == key, Job.status == "done").order_by(Job.id)
    ).all()


def cancel(session: Session, key: int, now: datetime) -> None:
    """One statement; the row locks are those the worker takes to publish. Index: ix_jobs_batch_id_status."""
    session.execute(
        update(Job)
        .where(Job.batch_id == key, Job.status.in_(LIVE))
        .values(status="cancelled", finished_at=now)
    )
