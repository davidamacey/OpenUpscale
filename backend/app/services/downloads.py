"""Finished files for the browser: one, or all of a batch as a zip that is made while it is sent."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy import Row
from sqlalchemy.orm import Session
from zipstream import ZipStream

from app import schemas_uploads
from app.config import Settings
from app.repositories import batches, jobs
from app.services import photo_areas
from app.services.errors import Conflict, NotFound


@dataclass(frozen=True)
class Archive:
    name: str
    size: int
    content: ZipStream


def _finished(settings: Settings, target: str) -> Path | None:
    """The file of a job, only when it really lies in the output folder."""
    base = settings.output_dir.resolve()
    try:
        file = (base / target).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    return file if file.is_relative_to(base) and file.is_file() else None


def file_of_job(session: Session, settings: Settings, job_id: UUID) -> Path:
    job = jobs.get(session, job_id)
    if job is None:
        raise NotFound("no such job")
    file = _finished(settings, job.target) if job.status == "done" else None
    if file is None:
        raise NotFound("there is no finished file of this job")
    photo = (job.root, job.path)
    if job.media == "photo" and photo_areas.is_judged(session, settings, photo, None):
        # The queue names its model.
        raise Conflict(photo_areas.BLIND)
    return file


def _results(
    session: Session, settings: Settings, batch_id: UUID
) -> tuple[str, Sequence[Row], dict[str, Path]]:
    batch = batches.get(session, batch_id)
    if batch is None:
        raise NotFound("no such batch")
    rows = batches.results(session, batch.id)
    photos = [(row.root, row.path) for row in rows if row.media == "photo"]
    if photo_areas.any_judged(session, settings, photos):
        raise Conflict(photo_areas.BLIND)
    found = {row.target: _finished(settings, row.target) for row in rows}
    return batch.label, rows, {target: file for target, file in found.items() if file}


def of_batch(session: Session, settings: Settings, batch_id: UUID) -> schemas_uploads.BatchFiles:
    _, rows, files = _results(session, settings, batch_id)
    return schemas_uploads.BatchFiles(
        files=len(files),
        bytes=sum(file.stat().st_size for file in files.values()),
        missing=len(rows) - len(files),
    )


def archive(session: Session, settings: Settings, batch_id: UUID) -> Archive:
    """Pictures and videos are compressed already, so they are only stored. That also tells the size first."""
    label, _, files = _results(session, settings, batch_id)
    if not files:
        raise NotFound("nothing of this batch is finished yet")
    parents = [str(PurePosixPath(target).parent) for target in files]
    base = os.path.commonpath(parents)
    content = ZipStream(sized=True)
    for target, file in files.items():
        content.add_path(file, str(PurePosixPath(target).relative_to(base)))
    name = PurePosixPath(label.replace("\\", "/")).name or "openupscale"
    return Archive(f"{name}.zip", len(content), content)
