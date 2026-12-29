"""Photos: what to choose from, plan, queue, compare and look at.

Every route is declared and none works yet: they answer 503 until their service is there
(docs/design/image_upscaling_plan.md, lane 2B).
"""

from __future__ import annotations

from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app import schemas, schemas_photos
from app.services.errors import Unavailable

router = APIRouter(tags=["photos"])
PICTURE = {200: {"content": {"image/webp": {}}}}


def _not_yet() -> NoReturn:
    raise Unavailable("photos cannot be upscaled in this version yet")


@router.get("/photos/options")
def photo_options() -> schemas_photos.PhotoOptions:
    _not_yet()


@router.get("/photos/browse")
def browse_photos(
    _root: Annotated[str, Query(alias="root", max_length=32)],
    _path: Annotated[str, Query(alias="path", max_length=4096)] = "",
    _cursor: Annotated[str | None, Query(alias="cursor", max_length=2048)] = None,
    _limit: Annotated[int, Query(alias="limit", ge=1, le=100)] = 100,
) -> schemas_photos.PhotoFolder:
    _not_yet()


@router.get("/photos/info")
def photo_info(
    _root: Annotated[str, Query(alias="root", max_length=32)],
    _path: Annotated[str, Query(alias="path", max_length=4096)],
) -> schemas_photos.PhotoInfo:
    _not_yet()


@router.post("/photos/plan")
def plan_photos(_request: schemas_photos.PhotoJobsRequest) -> schemas_photos.PhotoPlan:
    """What the same request would queue and leave out. It queues nothing."""
    _not_yet()


@router.post("/photos/jobs")
def queue_photos(_request: schemas_photos.PhotoJobsRequest) -> schemas_photos.QueuedPhotos:
    """One job for each photo, all in one batch."""
    _not_yet()


@router.post("/photos/previews")
def preview_photo(_request: schemas_photos.PhotoPreviewRequest) -> schemas.Preview:
    _not_yet()


@router.post("/photos/rounds")
def create_photo_round(_request: schemas_photos.PhotoRoundRequest) -> schemas.Round:
    _not_yet()


@router.get("/photos/presets")
def list_photo_presets() -> list[schemas_photos.PhotoPreset]:
    _not_yet()


@router.post("/photos/presets")
def create_photo_preset(
    _request: schemas_photos.PhotoPresetRequest,
) -> schemas_photos.PhotoPreset:
    _not_yet()


@router.put("/photos/presets/{preset_id}")
def update_photo_preset(
    preset_id: UUID, _request: schemas_photos.PhotoPresetRequest
) -> schemas_photos.PhotoPreset:
    _not_yet()


@router.delete("/photos/presets/{preset_id}", status_code=204)
def delete_photo_preset(preset_id: UUID) -> None:
    _not_yet()


@router.get(
    "/previews/{preview_id}/original/picture", response_class=FileResponse, responses=PICTURE
)
def preview_original_picture(preview_id: UUID) -> FileResponse:
    _not_yet()


@router.get(
    "/previews/{preview_id}/outputs/{output_id}/picture",
    response_class=FileResponse,
    responses=PICTURE,
)
def preview_picture(preview_id: UUID, output_id: UUID) -> FileResponse:
    _not_yet()


@router.get("/clips/{clip_id}/original/picture", response_class=FileResponse, responses=PICTURE)
def original_picture(clip_id: UUID) -> FileResponse:
    _not_yet()


@router.get("/outputs/{output_id}/picture", response_class=FileResponse, responses=PICTURE)
def output_picture(output_id: UUID) -> FileResponse:
    _not_yet()


@router.get("/jobs/{job_id}/picture", response_class=FileResponse, responses=PICTURE)
def job_picture(
    job_id: UUID,
    _of: Annotated[Literal["result", "source"], Query(alias="of")] = "result",
    _area: Annotated[
        schemas_photos.AreaText | None,
        Query(
            alias="area",
            description="x,y,w,h in pixels of the upright source, shown at full size; without it the whole "
            "photo, at the size of a screen",
        ),
    ] = None,
) -> FileResponse:
    """A finished photo or its source."""
    _not_yet()
