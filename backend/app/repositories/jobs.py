"""Queries on upscale jobs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, or_, select, update
from sqlalchemy.orm import Session

from app.models import Job
from app.repositories.text import has, words

LIVE = ("queued", "running")


def add(session: Session, job: Job) -> None:
    session.add(job)


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Job | None:
    """Index: uq_jobs_public_id."""
    query = select(Job).where(Job.public_id == public_id)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def live_by_targets(session: Session, targets: list[str]) -> dict[str, Job]:
    """Index: uq_jobs_live_target."""
    query = select(Job).where(Job.target.in_(targets), Job.status.in_(LIVE))
    return {job.target: job for job in session.scalars(query)}


def page_query(cursor: UUID | None, limit: int, q: str = "", status: str | None = None) -> Select:
    """Index: pk_jobs (newest first), uq_jobs_public_id for the cursor; ix_jobs_path_trgm for words and
    ix_jobs_status_id for a status."""
    query = select(Job).where(*(has(Job.path, word) for word in words(q)))
    if status:
        query = query.where(Job.status == status)
    if cursor:
        query = query.where(
            Job.id < select(Job.id).where(Job.public_id == cursor).scalar_subquery()
        )
    return query.order_by(Job.id.desc()).limit(limit)


def page(
    session: Session, cursor: UUID | None, limit: int, q: str = "", status: str | None = None
) -> list[Job]:
    return list(session.scalars(page_query(cursor, limit, q, status)))


def claim(session: Session, public_id: UUID, now: datetime) -> bool:
    """Compare-and-set, so a cancelled or repeated task does nothing. Index: uq_jobs_public_id."""
    result = session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "queued")
        .values(status="running", heartbeat_at=now)
    )
    return result.rowcount == 1


def renew(session: Session, public_id: UUID, now: datetime) -> bool:
    """Say that the job is still being worked on. False when it was cancelled. Index: uq_jobs_public_id."""
    result = session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "running")
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def set_log(session: Session, public_id: UUID, log: str) -> None:
    session.execute(update(Job).where(Job.public_id == public_id).values(log=log))


def requeue_stale(session: Session, stale_before: datetime) -> list[UUID]:
    """Queue again what nobody works on any more. Index: ix_jobs_status_id."""
    query = (
        update(Job)
        .where(
            Job.status == "running",
            or_(Job.heartbeat_at.is_(None), Job.heartbeat_at < stale_before),
        )
        .values(status="queued", heartbeat_at=None)
        .returning(Job.public_id)
        .execution_options(synchronize_session=False)
    )
    return list(session.scalars(query))


def queued_ids(session: Session) -> list[UUID]:
    """Index: ix_jobs_status_id."""
    return list(
        session.scalars(select(Job.public_id).where(Job.status == "queued").order_by(Job.id))
    )
