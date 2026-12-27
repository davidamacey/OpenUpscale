"""Queries on what was measured of videos."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import exists, or_, select, update
from sqlalchemy.orm import Session

from app.models import MediaScan

LIVE = ("queued", "running")


def add(session: Session, scan: MediaScan) -> None:
    session.add(scan)


def get(session: Session, root: str, path: str, *, lock: bool = False) -> MediaScan | None:
    """Index: uq_media_scans_root_path."""
    query = select(MediaScan).where(MediaScan.root == root, MediaScan.path == path)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def any_waiting(session: Session) -> bool:
    """Index: ix_media_scans_status_id."""
    return bool(session.scalar(select(exists().where(MediaScan.status == "queued"))))


def claim_next(session: Session, now: datetime) -> MediaScan | None:
    """The first that waits, now this worker's. Index: ix_media_scans_status_id."""
    query = select(MediaScan).where(MediaScan.status == "queued").order_by(MediaScan.id).limit(1)
    row = session.scalar(query.with_for_update(skip_locked=True))
    if row is not None:
        row.status, row.heartbeat_at = "running", now
    return row


def renew(session: Session, key: int, now: datetime) -> bool:
    """Say that it is still being measured. Index: pk_media_scans."""
    result = session.execute(
        update(MediaScan)
        .where(MediaScan.id == key, MediaScan.status == "running")
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def finish(session: Session, key: int, status: str, found: dict | None) -> None:
    """Does nothing when it is already finished, so it can be repeated. Index: pk_media_scans."""
    session.execute(
        update(MediaScan)
        .where(MediaScan.id == key, MediaScan.status == "running")
        .values(status=status, found=found, heartbeat_at=None)
    )


def requeue_stale(session: Session, stale_before: datetime) -> None:
    """Index: ix_media_scans_status_id."""
    session.execute(
        update(MediaScan)
        .where(
            MediaScan.status == "running",
            or_(MediaScan.heartbeat_at.is_(None), MediaScan.heartbeat_at < stale_before),
        )
        .values(status="queued", heartbeat_at=None)
    )
