"""Queries on what people uploaded."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Row, delete, exists, func, select, update
from sqlalchemy.orm import Session, contains_eager

from app.config import UPLOADS
from app.models import Batch, Clip, Job, Preview, Round, UploadFile, UploadSet
from app.repositories.jobs import LIVE

RECEIVING, CHECKING, READY, REFUSED = "receiving", "checking", "ready", "refused"


def add_set(session: Session, row: UploadSet) -> None:
    session.add(row)


def add_file(session: Session, row: UploadFile) -> None:
    session.add(row)


def get_set(session: Session, public_id: UUID, *, lock: bool = False) -> UploadSet | None:
    """Index: uq_upload_sets_public_id."""
    query = select(UploadSet).where(UploadSet.public_id == public_id)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def page(session: Session, media: str | None, cursor: UUID | None, limit: int) -> list[UploadSet]:
    """Newest first. Index: ix_upload_sets_media_id or pk_upload_sets, uq_upload_sets_public_id for the cursor."""
    query = select(UploadSet)
    if media:
        query = query.where(UploadSet.media == media)
    if cursor:
        after = select(UploadSet.id).where(UploadSet.public_id == cursor).scalar_subquery()
        query = query.where(UploadSet.id < after)
    return list(session.scalars(query.order_by(UploadSet.id.desc()).limit(limit)))


def counts(session: Session, keys: list[int]) -> dict[int, dict[str, int]]:
    """Files by status, for each set. Index: ix_upload_files_set_id_id."""
    query = (
        select(UploadFile.set_id, UploadFile.status, func.count())
        .where(UploadFile.set_id.in_(keys))
        .group_by(UploadFile.set_id, UploadFile.status)
    )
    found: dict[int, dict[str, int]] = {key: {} for key in keys}
    for key, status, number in session.execute(query):
        found[key][status] = number
    return found


def booked_bytes(session: Session) -> int:
    """Of every upload, also of what is still to arrive. Reads all sets, which are few."""
    return int(session.scalar(select(func.coalesce(func.sum(UploadSet.bytes), 0))))


def files(
    session: Session, key: int, status: str | None, cursor: UUID | None, limit: int
) -> list[UploadFile]:
    """Of one set, in the order in which they came. Index: ix_upload_files_set_id_id, uq_upload_files_public_id for
    the cursor."""
    query = select(UploadFile).where(UploadFile.set_id == key)
    if status:
        query = query.where(UploadFile.status == status)
    if cursor:
        after = select(UploadFile.id).where(UploadFile.public_id == cursor).scalar_subquery()
        query = query.where(UploadFile.id > after)
    return list(session.scalars(query.order_by(UploadFile.id).limit(limit)))


def file_ids(session: Session, key: int) -> list[UUID]:
    """Index: ix_upload_files_set_id_id."""
    return list(session.scalars(select(UploadFile.public_id).where(UploadFile.set_id == key)))


def taken_paths(session: Session, key: int, paths: Sequence[str]) -> set[str]:
    """Which of these a file of the set has already. Index: uq_upload_files_set_id_path."""
    query = select(UploadFile.path).where(UploadFile.set_id == key, UploadFile.path.in_(paths))
    return set(session.scalars(query))


def book(session: Session, key: int, size: int, now: datetime) -> None:
    """One more file of so many bytes. Index: pk_upload_sets."""
    session.execute(
        update(UploadSet)
        .where(UploadSet.id == key)
        .values(files=UploadSet.files + 1, bytes=UploadSet.bytes + size, last_used_at=now)
    )


def unbook(session: Session, key: int, size: int, files: int = 0) -> None:
    """Index: pk_upload_sets."""
    session.execute(
        update(UploadSet)
        .where(UploadSet.id == key)
        .values(files=UploadSet.files - files, bytes=UploadSet.bytes - size)
    )


def receiving(session: Session) -> Sequence[Row]:
    """(public id, bytes, created_at) of the files that have not arrived in full. Index: ix_upload_files_status_id."""
    query = select(UploadFile.public_id, UploadFile.bytes, UploadFile.created_at)
    return session.execute(query.where(UploadFile.status == RECEIVING)).all()


def arrived(session: Session, public_id: UUID) -> bool:
    """To be checked now. False when it was already. Index: uq_upload_files_public_id."""
    result = session.execute(
        update(UploadFile)
        .where(UploadFile.public_id == public_id, UploadFile.status == RECEIVING)
        .values(status=CHECKING)
    )
    return result.rowcount == 1


def any_to_check(session: Session) -> bool:
    """Index: ix_upload_files_status_id."""
    waits = exists().where(UploadFile.status == CHECKING, UploadFile.heartbeat_at.is_(None))
    return bool(session.scalar(select(waits)))


def claim_checks(session: Session, now: datetime, limit: int) -> list[UploadFile]:
    """The first that wait, with their sets, all of one medium. Index: ix_upload_files_status_id."""
    query = (
        select(UploadFile)
        .join(UploadFile.set)
        .options(contains_eager(UploadFile.set))
        .where(UploadFile.status == CHECKING, UploadFile.heartbeat_at.is_(None))
        .order_by(UploadFile.id)
        .limit(limit)
        .with_for_update(skip_locked=True, of=UploadFile)
    )
    rows = list(session.scalars(query))
    rows = [row for row in rows if row.set.media == rows[0].set.media]
    for row in rows:
        row.heartbeat_at = now
    return rows


def release(session: Session, keys: list[int]) -> None:
    """Not checked after all: they wait again. Index: pk_upload_files."""
    session.execute(
        update(UploadFile)
        .where(UploadFile.id.in_(keys), UploadFile.status == CHECKING)
        .values(heartbeat_at=None)
    )


def requeue_stale(session: Session, stale_before: datetime) -> None:
    """Index: ix_upload_files_status_id."""
    session.execute(
        update(UploadFile)
        .where(UploadFile.status == CHECKING, UploadFile.heartbeat_at < stale_before)
        .values(heartbeat_at=None)
    )


def lock_file(session: Session, public_id: UUID) -> UploadFile | None:
    """With its set. Index: uq_upload_files_public_id."""
    query = (
        select(UploadFile)
        .join(UploadFile.set)
        .options(contains_eager(UploadFile.set))
        .where(UploadFile.public_id == public_id)
        .with_for_update(of=UploadFile)
    )
    return session.scalar(query.execution_options(populate_existing=True))


def remove_file(session: Session, row: UploadFile) -> None:
    """Index: pk_upload_files."""
    unbook(session, row.set_id, 0 if row.status == REFUSED else row.bytes, files=1)
    session.delete(row)


def remove_set(session: Session, key: int) -> None:
    """With its files. Index: pk_upload_sets, ix_upload_files_set_id_id."""
    session.execute(delete(UploadSet).where(UploadSet.id == key))


def folders(session: Session) -> set[str]:
    """Of every set. Reads all sets, which are few."""
    return set(session.scalars(select(UploadSet.folder)))


def name_of(session: Session, folder: str) -> str | None:
    """What people called the set. Index: uq_upload_sets_folder."""
    return session.scalar(select(UploadSet.name).where(UploadSet.folder == folder))


def known(session: Session, public_ids: list[UUID]) -> set[UUID]:
    """Which of these files are there. Index: uq_upload_files_public_id."""
    query = select(UploadFile.public_id).where(UploadFile.public_id.in_(public_ids))
    return set(session.scalars(query))


def unused_since(session: Session, before: datetime) -> list[UploadSet]:
    """Reads all sets, which are few."""
    return list(session.scalars(select(UploadSet).where(UploadSet.last_used_at < before)))


def _below(root: ColumnElement[str], path: ColumnElement[str], folder: str) -> ColumnElement[bool]:
    return (root == UPLOADS) & path.startswith(f"{folder}/", autoescape=True)


def in_use(session: Session, folder: str) -> bool:
    """A job or a preview reads it, or a round that is not judged yet. Index: ix_jobs_status_id,
    ix_previews_status_id, and ix_rounds_status_id with uq_clips_round_id_position."""
    asked = (
        select(Job.id).where(Job.status.in_(LIVE), _below(Job.root, Job.path, folder)),
        select(Preview.id).where(
            Preview.status.in_(LIVE), _below(Preview.root, Preview.path, folder)
        ),
        select(Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(Round.status.in_(("rendering", "ready")), _below(Clip.root, Clip.path, folder)),
    )
    return any(session.scalar(query.limit(1)) is not None for query in asked)


def last_used(session: Session, folder: str) -> datetime | None:
    """When a job or a preview was made of it last, or finished. Index: ix_jobs_path_trgm; the previews of a week are
    read whole."""
    jobs = select(func.max(func.coalesce(Job.finished_at, Job.created_at)))
    previews = select(func.max(Preview.created_at))
    found = (
        session.scalar(jobs.where(_below(Job.root, Job.path, folder))),
        session.scalar(previews.where(_below(Preview.root, Preview.path, folder))),
    )
    return max((time for time in found if time), default=None)


def remove_jobs(session: Session, folder: str) -> None:
    """The finished jobs of a set, and the batches that have no other. Index: ix_jobs_path_trgm, pk_batches and
    ix_jobs_batch_id_status."""
    of_set = (_below(Job.root, Job.path, folder), Job.status.not_in(LIVE))
    batches = set(session.scalars(select(Job.batch_id).where(*of_set).distinct())) - {None}
    session.execute(delete(Job).where(*of_set).execution_options(synchronize_session=False))
    session.execute(
        delete(Batch)
        .where(Batch.id.in_(batches), ~exists().where(Job.batch_id == Batch.id))
        .execution_options(synchronize_session=False)
    )
