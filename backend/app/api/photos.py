"""Photos: what to choose from, plan, queue, compare and look at."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app import schemas, schemas_photos
from app.api.deps import Config, Db, Plex
from app.services import photo_options as choices
from app.services import (
    photo_pictures,
    photo_presets,
    photo_rounds,
    photos,
    previews,
)

router = APIRouter(tags=["photos"])
PICTURE = {200: {"content": {"image/webp": {}}}}
RootText = Annotated[str, Query(max_length=32)]
PathText = Annotated[str, Query(max_length=4096)]


def _picture(path: Path) -> FileResponse:
    # Not kept by the browser: a round that is made later may have to hide it.
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "no-store"})


@router.get("/photos/options")
def photo_options(db: Db) -> schemas_photos.PhotoOptions:
    return choices.listing(db)


@router.get("/photos/browse")
def browse_photos(
    settings: Config,
    plex: Plex,
    root: RootText,
    path: PathText = "",
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> schemas_photos.PhotoFolder:
    return photos.browse(settings, plex, root, path, cursor, limit)


@router.get("/photos/info")
def photo_info(settings: Config, root: RootText, path: PathText) -> schemas_photos.PhotoInfo:
    return photos.info(settings, root, path)


@router.post("/photos/plan")
def plan_photos(
    request: schemas_photos.PhotoJobsRequest, db: Db, settings: Config
) -> schemas_photos.PhotoPlan:
    """What the same request would queue and leave out. It queues nothing."""
    return photos.plan(db, settings, request)


@router.post("/photos/jobs")
def queue_photos(
    request: schemas_photos.PhotoJobsRequest, db: Db, settings: Config
) -> schemas_photos.QueuedPhotos:
    """One job for each photo, all in one batch."""
    return photos.queue(db, settings, request)


@router.post("/photos/previews")
def preview_photo(
    request: schemas_photos.PhotoPreviewRequest, db: Db, settings: Config
) -> schemas.Preview:
    return previews.create_of_photo(db, settings, request)


@router.post("/photos/rounds")
def create_photo_round(
    request: schemas_photos.PhotoRoundRequest, db: Db, settings: Config
) -> schemas.Round:
    return photo_rounds.create(db, settings, request)


@router.get("/photos/presets")
def list_photo_presets(db: Db, settings: Config) -> list[schemas_photos.PhotoPreset]:
    return photo_presets.listing(db, settings)


@router.post("/photos/presets")
def create_photo_preset(
    request: schemas_photos.PhotoPresetRequest, db: Db, settings: Config
) -> schemas_photos.PhotoPreset:
    return photo_presets.create(db, settings, request)


@router.put("/photos/presets/{preset_id}")
def update_photo_preset(
    preset_id: UUID, request: schemas_photos.PhotoPresetRequest, db: Db, settings: Config
) -> schemas_photos.PhotoPreset:
    return photo_presets.update(db, settings, preset_id, request)


@router.delete("/photos/presets/{preset_id}", status_code=204)
def delete_photo_preset(preset_id: UUID, db: Db) -> None:
    photo_presets.remove(db, preset_id)


@router.get(
    "/previews/{preview_id}/original/picture", response_class=FileResponse, responses=PICTURE
)
def preview_original_picture(preview_id: UUID, db: Db, settings: Config) -> FileResponse:
    return _picture(previews.picture_file(db, settings, preview_id))


@router.get(
    "/previews/{preview_id}/outputs/{output_id}/picture",
    response_class=FileResponse,
    responses=PICTURE,
)
def preview_picture(preview_id: UUID, output_id: UUID, db: Db, settings: Config) -> FileResponse:
    return _picture(previews.picture_file(db, settings, preview_id, output_id))


@router.get("/clips/{clip_id}/original/picture", response_class=FileResponse, responses=PICTURE)
def original_picture(clip_id: UUID, db: Db, settings: Config) -> FileResponse:
    return _picture(photo_rounds.original_file(db, settings, clip_id))


@router.get("/outputs/{output_id}/picture", response_class=FileResponse, responses=PICTURE)
def output_picture(output_id: UUID, db: Db, settings: Config) -> FileResponse:
    return _picture(photo_rounds.picture_file(db, settings, output_id))


@router.get("/jobs/{job_id}/picture", response_class=FileResponse, responses=PICTURE)
def job_picture(
    job_id: UUID,
    db: Db,
    settings: Config,
    of: Literal["result", "source"] = "result",
    area: Annotated[
        schemas_photos.AreaText | None,
        Query(
            description="x,y,w,h in pixels of the upright source, shown at full size; without it the whole "
            "photo, at the size of a screen",
        ),
    ] = None,
) -> FileResponse:
    """A finished photo or its source."""
    return _picture(photo_pictures.of_job(db, settings, job_id, of, area))
