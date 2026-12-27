"""Queries on the model files. The table holds one row for each file of models/manifest.tsv, at most."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.models import ModelFile

BUSY = ("queued", "running")


def add(session: Session, file: ModelFile) -> None:
    session.add(file)


def listing(session: Session) -> dict[str, ModelFile]:
    """By name. Index: none, the table is as small as the manifest."""
    query = select(ModelFile).execution_options(populate_existing=True)
    return {row.name: row for row in session.scalars(query)}


def get(session: Session, name: str, *, lock: bool = False) -> ModelFile | None:
    """Index: uq_model_files_name."""
    query = select(ModelFile).where(ModelFile.name == name)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def claim_next(session: Session, now: datetime) -> ModelFile | None:
    """The first file with something to do, now this worker's."""
    query = select(ModelFile).where(ModelFile.status == "queued").order_by(ModelFile.id).limit(1)
    row = session.scalar(query.with_for_update(skip_locked=True))
    if row is not None:
        row.status, row.heartbeat_at = "running", now
    return row


def update_file(session: Session, name: str, **values: str | int | bool | datetime | None) -> None:
    """Index: uq_model_files_name."""
    session.execute(update(ModelFile).where(ModelFile.name == name).values(**values))


def requeue_stale(session: Session, stale_before: datetime) -> None:
    """What nobody works on any more: a download goes on from the part that is there."""
    session.execute(
        update(ModelFile)
        .where(
            ModelFile.status == "running",
            or_(ModelFile.heartbeat_at.is_(None), ModelFile.heartbeat_at < stale_before),
        )
        .values(status="queued", heartbeat_at=None)
    )
