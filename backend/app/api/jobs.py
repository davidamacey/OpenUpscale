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
) -> schemas.QueuedBatch:
    return jobs.create(db, settings, queue, request)


@router.post("/plan")
def plan_jobs(request: schemas.JobRequest, db: Db, settings: Config) -> schemas.QueuePlan:
    """What the same request would queue and leave out. It queues nothing."""
    return jobs.plan(db, settings, request)


@router.get("")
def list_jobs(
    db: Db, query: Annotated[schemas.JobQuery, Query()]
) -> schemas.Page[schemas.JobSummary]:
    return jobs.page(db, query)


@router.get("/{job_id}")
def get_job(job_id: UUID, db: Db) -> schemas.Job:
    return jobs.get(db, job_id)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: UUID, db: Db) -> schemas.Job:
    return jobs.cancel(db, job_id)


@router.post("/{job_id}/retry")
def retry_job(job_id: UUID, db: Db, queue: Queue) -> schemas.Job:
    return jobs.retry(db, queue, job_id)


@router.post("/{job_id}/move")
def move_job(job_id: UUID, _where: schemas.MoveRequest, db: Db) -> schemas.Job:
    return jobs.move_to_top(db, job_id)
