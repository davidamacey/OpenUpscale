"""Queries on upscale jobs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.models import Job

LIVE = ("queued", "running")


def add(session: Session, job: Job) -> None:
    session.add(job)


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Job | None:
    """Index: uq_jobs_public_id."""
    query = select(Job).where(Job.public_id == public_id)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def status(session: Session, public_id: UUID) -> str | None:
    """Index: uq_jobs_public_id."""
    return session.scalar(select(Job.status).where(Job.public_id == public_id))


def live_by_targets(session: Session, targets: list[str]) -> dict[str, Job]:
    """Index: uq_jobs_live_target."""
    query = select(Job).where(Job.target.in_(targets), Job.status.in_(LIVE))
    return {job.target: job for job in session.scalars(query)}


def page_query(cursor: UUID | None, limit: int) -> Select:
    """Index: pk_jobs (newest first), uq_jobs_public_id for the cursor."""
    query = select(Job)
    if cursor:
        query = query.where(
            Job.id < select(Job.id).where(Job.public_id == cursor).scalar_subquery()
        )
    return query.order_by(Job.id.desc()).limit(limit)


def page(session: Session, cursor: UUID | None, limit: int) -> list[Job]:
    return list(session.scalars(page_query(cursor, limit)))


def claim(session: Session, public_id: UUID) -> bool:
    """Compare-and-set, so a cancelled or repeated task does nothing. Index: uq_jobs_public_id."""
    result = session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "queued")
        .values(status="running")
    )
    return result.rowcount == 1


def set_log(session: Session, public_id: UUID, log: str) -> None:
    session.execute(update(Job).where(Job.public_id == public_id).values(log=log))


def requeue_running(session: Session) -> None:
    """Index: ix_jobs_status_id."""
    session.execute(update(Job).where(Job.status == "running").values(status="queued"))


def queued_ids(session: Session) -> list[UUID]:
    """Index: ix_jobs_status_id."""
    return list(
        session.scalars(select(Job.public_id).where(Job.status == "queued").order_by(Job.id))
    )
