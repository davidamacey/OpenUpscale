"""Upscale jobs."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app import schemas
from app.api.deps import Config, Db, Queue
from app.services import jobs

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("")
def create_jobs(
    request: schemas.JobRequest, db: Db, settings: Config, queue: Queue
) -> schemas.QueuedJobs:
    return jobs.create(db, settings, queue, request)


@router.get("")
def list_jobs(
    db: Db, cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=25)] = 25
) -> schemas.Page[schemas.Job]:
    return jobs.page(db, cursor, limit)


@router.get("/{job_id}")
def get_job(job_id: UUID, db: Db) -> schemas.Job:
    return jobs.get(db, job_id)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: UUID, db: Db) -> schemas.Job:
    return jobs.cancel(db, job_id)
