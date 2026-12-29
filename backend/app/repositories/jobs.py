"""Queries on upscale jobs."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, case, func, or_, select, tuple_, update
from sqlalchemy.orm import Session, joinedload

from app.models import Job, utcnow
from app.repositories.lease import Gone
from app.repositories.text import has, words

LIVE = ("queued", "running")
# A job that takes its worker or the machine down would otherwise start again for ever. A planned restart counts too.
MAX_INTERRUPTIONS = 3
STOPPED = {
    medium: f"the worker stopped {MAX_INTERRUPTIONS} times during this {medium}: "
    "see `./openupscale.sh logs worker`"
    for medium in ("video", "photo")
}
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


def live_paths(session: Session, root: str, paths: list[str]) -> set[str]:
    """Which of these videos have a job that waits or runs, whatever it makes. Index: ix_jobs_status_id."""
    query = select(Job.path).where(Job.status.in_(LIVE), Job.root == root, Job.path.in_(paths))
    return set(session.scalars(query))


def page_query(
    cursor: UUID | None,
    limit: int,
    q: str = "",
    status: str | None = None,
    view: str | None = None,
    media: str | None = None,
) -> Select:
    """Index: pk_jobs (newest first), uq_jobs_public_id for the cursor; ix_jobs_path_trgm for words,
    ix_jobs_status_id for a status and ix_jobs_waiting for those waiting, which come in their order, or
    ix_jobs_waiting_video and ix_jobs_waiting_photo for those of one medium; ix_jobs_media_id for the others of
    one."""
    query = select(Job).where(*(has(Job.path, word) for word in words(q)))
    if status:
        query = query.where(Job.status == status)
    if media:
        query = query.where(Job.media == media)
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
    media: str | None = None,
) -> list[Job]:
    return list(session.scalars(page_query(cursor, limit, q, status, view, media)))


def waiting(session: Session) -> int:
    """Index: ix_jobs_waiting."""
    return session.scalar(select(func.count()).select_from(Job).where(Job.status == "queued"))


def any_waiting(session: Session, media: str) -> bool:
    """Index: ix_jobs_waiting_video or ix_jobs_waiting_photo."""
    query = select(Job.id).where(Job.status == "queued", Job.media == media).limit(1)
    return session.scalar(query) is not None


def states(session: Session, public_ids: list[UUID]) -> dict[UUID, tuple]:
    """(status, heartbeat) of those that exist. Index: uq_jobs_public_id."""
    query = select(Job.public_id, Job.status, Job.heartbeat_at).where(Job.public_id.in_(public_ids))
    return {row[0]: tuple(row[1:]) for row in session.execute(query)}


def running_videos(session: Session) -> list[Job]:
    """At most one for each card. Index: ix_jobs_status_id."""
    query = select(Job).where(Job.status == "running", Job.media == "video").order_by(Job.id)
    return list(session.scalars(query))


def medium_with(session: Session, engine: str, clean: str | None) -> str | None:
    """What waits or runs with this model, a video or a photo; clean: the clean-up that it does. Index:
    ix_jobs_status_id."""
    uses = Job.engine == engine
    if clean:
        uses = or_(uses, Job.photo_settings["clean"].as_string() == clean)
    query = select(Job.media).where(Job.status.in_(LIVE), uses)
    return session.scalar(query.limit(1))


def waiting_media(session: Session) -> list:
    """(medium, media folder) of the waiting jobs. Index: ix_jobs_status_id."""
    query = select(Job.media, Job.root).where(Job.status == "queued").distinct()
    return list(session.execute(query))


def waiting_by_recipe(session: Session) -> list:
    """(model, height, number of videos waiting). Index: ix_jobs_status_id."""
    query = select(Job.engine, Job.height, func.count()).where(
        Job.status == "queued", Job.media == "video"
    )
    return list(session.execute(query.group_by(Job.engine, Job.height)))


def recent_times(session: Session, limit: int) -> list:
    """(model, height, start, end) of the last finished videos. Index: ix_jobs_finished."""
    query = (
        select(Job.engine, Job.height, Job.started_at, Job.finished_at)
        .where(
            Job.media == "video",
            Job.status == "done",
            Job.started_at.is_not(None),
            Job.output_bytes.is_not(None),
        )
        .order_by(Job.id.desc())
    )
    return list(session.execute(query.limit(limit)))


def first_position(session: Session) -> int:
    """Index: ix_jobs_waiting."""
    query = select(Job.position).where(Job.status == "queued").order_by(Job.position).limit(1)
    return session.scalar(query) or 0


def claim_next_query(card: int, without: Collection[str] = (), media: str = "video") -> Select:
    """Two workers never wait for each other and never take the same row.
    https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE"""
    query = select(Job).where(
        Job.status == "queued", Job.media == media, or_(Job.card.is_(None), Job.card == card)
    )
    if without:
        query = query.where(Job.engine.not_in(without))
    query = query.order_by(Job.position, Job.id)
    return query.limit(1).with_for_update(skip_locked=True)


def claim_next(
    session: Session,
    worker: str,
    card: int,
    now: datetime,
    without: Collection[str] = (),
    media: str = "video",
) -> UUID | None:
    """The first job of this medium that waits for this card or for any, now this worker's; without: models it
    cannot run. Index: ix_jobs_waiting_video or ix_jobs_waiting_photo."""
    job = session.scalar(claim_next_query(card, without, media))
    if job is None:
        return None
    job.status, job.worker = "running", worker
    job.started_at = job.heartbeat_at = now
    job.finished_at = None
    return job.public_id


def renew(session: Session, public_id: UUID, worker: str, now: datetime) -> bool:
    """Say that the job is still being worked on. False when it was cancelled or taken over. Index:
    uq_jobs_public_id."""
    result = session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "running", Job.worker == worker)
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def set_progress(
    session: Session, public_id: UUID, worker: str, **values: str | float | None
) -> None:
    """The log and how far this worker is. Index: uq_jobs_public_id."""
    session.execute(
        update(Job)
        .where(Job.public_id == public_id, Job.status == "running", Job.worker == worker)
        .values(**values)
    )


def requeue_stale(session: Session, gone: Gone) -> None:
    """Its work waits again, or fails when this was one time too many. Index: ix_jobs_status_id."""
    _stopped(session, gone.matches(Job))


def interrupt(session: Session, public_id: UUID, worker: str) -> None:
    """The same for one job of a worker that goes on. Index: uq_jobs_public_id."""
    _stopped(session, (Job.public_id == public_id) & (Job.worker == worker))


def _stopped(session: Session, those: ColumnElement[bool]) -> None:
    lost = (
        update(Job)
        .where(Job.status == "running", those)
        .values(heartbeat_at=None, interrupted=Job.interrupted + 1)
        .execution_options(synchronize_session=False)
    )
    # First: what stays running is then queued again.
    session.execute(
        lost.where(Job.interrupted >= MAX_INTERRUPTIONS - 1).values(
            status="failed",
            note=case(STOPPED, value=Job.media),
            finished_at=utcnow(),
        )
    )
    session.execute(lost.values(status="queued", **NOT_STARTED))
