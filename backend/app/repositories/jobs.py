"""Queries on upscale jobs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select, tuple_, update
from sqlalchemy.orm import Session, joinedload

from app.models import Job
from app.repositories.text import has, words

LIVE = ("queued", "running")
VIEWS = {"now": ("running",), "finished": ("done", "failed", "cancelled")}
NOT_STARTED = {
    name: None
    for name in ("stage", "frames_done", "frames_total", "fps", "started_at", "finished_at")
}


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


def page_query(
    cursor: UUID | None,
    limit: int,
    q: str = "",
    status: str | None = None,
    view: str | None = None,
) -> Select:
    """Index: pk_jobs (newest first), uq_jobs_public_id for the cursor; ix_jobs_path_trgm for words,
    ix_jobs_status_id for a status and ix_jobs_waiting for those waiting, which come in their order."""
    query = select(Job).where(*(has(Job.path, word) for word in words(q)))
    if status:
        query = query.where(Job.status == status)
    if view == "waiting":
        query = query.where(Job.status == "queued").order_by(Job.position, Job.id)
        if cursor:
            after = select(Job.position, Job.id).where(Job.public_id == cursor).scalar_subquery()
            query = query.where(tuple_(Job.position, Job.id) > after)
    else:
        if view:
            query = query.where(Job.status.in_(VIEWS[view]))
        if cursor:
            after = select(Job.id).where(Job.public_id == cursor).scalar_subquery()
            query = query.where(Job.id < after)
        query = query.order_by(Job.id.desc())
    return query.options(joinedload(Job.batch)).limit(limit)


def page(
    session: Session,
    cursor: UUID | None,
    limit: int,
    q: str = "",
    status: str | None = None,
    view: str | None = None,
) -> list[Job]:
    return list(session.scalars(page_query(cursor, limit, q, status, view)))


def waiting(session: Session) -> int:
    """Index: ix_jobs_waiting."""
    return session.scalar(select(func.count()).select_from(Job).where(Job.status == "queued"))


def running(session: Session) -> Job | None:
    """The job that has run longest. Index: ix_jobs_status_id."""
    return session.scalar(select(Job).where(Job.status == "running").order_by(Job.id).limit(1))


def any_live_with(session: Session, engine: str) -> bool:
    """A job with this model waits or runs. Index: ix_jobs_status_id."""
    query = select(Job.id).where(Job.status.in_(LIVE), Job.engine == engine).limit(1)
    return session.scalar(query) is not None


def waiting_by_recipe(session: Session) -> list:
    """(model, height, number of jobs waiting). Index: ix_jobs_status_id."""
    query = select(Job.engine, Job.height, func.count()).where(Job.status == "queued")
    return list(session.execute(query.group_by(Job.engine, Job.height)))


def recent_times(session: Session, limit: int) -> list:
    """(model, height, start, end) of the last finished jobs. Index: ix_jobs_finished."""
    query = (
        select(Job.engine, Job.height, Job.started_at, Job.finished_at)
        .where(Job.status == "done", Job.started_at.is_not(None), Job.output_bytes.is_not(None))
        .order_by(Job.id.desc())
    )
    return list(session.execute(query.limit(limit)))


def first_position(session: Session) -> int:
    """Index: ix_jobs_waiting."""
    query = select(Job.position).where(Job.status == "queued").order_by(Job.position).limit(1)
    return session.scalar(query) or 0


def claim_next_query() -> Select:
    """Two workers never wait for each other and never take the same row.
    https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE"""
    query = select(Job).where(Job.status == "queued").order_by(Job.position, Job.id)
    return query.limit(1).with_for_update(skip_locked=True)


def claim_next(session: Session, worker: str, now: datetime) -> UUID | None:
    """The first job that waits, now this worker's. Index: ix_jobs_waiting."""
    job = session.scalar(claim_next_query())
    if job is None:
        return None
    job.status, job.worker = "running", worker
    job.started_at = job.heartbeat_at = now
    job.finished_at = None
    return job.public_id


def renew(session: Session, public_id: UUID, now: datetime) -> bool:
    """Say that the job is still being worked on. False when it was cancelled. Index: uq_jobs_public_id."""
    result = session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "running")
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def set_progress(session: Session, public_id: UUID, **values: str | float | None) -> None:
    """The log and how far it is. Index: uq_jobs_public_id."""
    session.execute(update(Job).where(Job.public_id == public_id).values(**values))


def requeue_stale(session: Session, worker: str, stale_before: datetime, expired: datetime) -> None:
    """Queue again what nobody works on any more: this worker's own by stale_before, and another's only when its
    lease has run out. Index: ix_jobs_status_id."""
    own = or_(Job.worker.is_(None), Job.worker == worker)
    session.execute(
        update(Job)
        .where(
            Job.status == "running",
            or_(
                Job.heartbeat_at.is_(None),
                and_(own, Job.heartbeat_at < stale_before),
                Job.heartbeat_at < expired,
            ),
        )
        .values(status="queued", heartbeat_at=None, **NOT_STARTED)
        .execution_options(synchronize_session=False)
    )
