"""Previews: compare settings on a few seconds of a video."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app import schemas
from app.api.deps import Config, Db, Queue
from app.api.rounds import VIDEO
from app.services import previews

router = APIRouter(tags=["previews"])


@router.post("/previews")
def create_preview(
    request: schemas.PreviewRequest, db: Db, settings: Config, queue: Queue
) -> schemas.Preview:
    return previews.create(db, settings, queue, request)


@router.post("/jobs/{job_id}/preview")
def preview_job(
    job_id: UUID, request: schemas.JobPreviewRequest, db: Db, settings: Config, queue: Queue
) -> schemas.Preview:
    return previews.of_job(db, settings, queue, job_id, request)


@router.get("/previews/{preview_id}")
def get_preview(preview_id: UUID, db: Db, settings: Config) -> schemas.Preview:
    return previews.get(db, settings, preview_id)


@router.post("/previews/{preview_id}/cancel")
def cancel_preview(preview_id: UUID, db: Db, settings: Config) -> schemas.Preview:
    return previews.cancel(db, settings, preview_id)


@router.get("/previews/{preview_id}/original", response_class=FileResponse, responses=VIDEO)
def preview_original(preview_id: UUID, db: Db, settings: Config) -> FileResponse:
    path = previews.video_file(db, settings, preview_id)
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.get(
    "/previews/{preview_id}/outputs/{output_id}/video",
    response_class=FileResponse,
    responses=VIDEO,
)
def preview_video(preview_id: UUID, output_id: UUID, db: Db, settings: Config) -> FileResponse:
    path = previews.video_file(db, settings, preview_id, output_id)
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.post("/previews/{preview_id}/outputs/{output_id}/queue")
def queue_preview(
    preview_id: UUID,
    output_id: UUID,
    request: schemas.QueuePreview,
    db: Db,
    settings: Config,
    queue: Queue,
) -> schemas.QueuedBatch:
    return previews.queue(db, settings, queue, preview_id, output_id, request)
