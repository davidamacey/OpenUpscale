"""A finished photo or its source for the page: whole at the size of a screen, or a part at full size."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Job
from app.repositories import jobs as repo
from app.schemas_photo_values import Area
from app.schemas_photos import MAX_SHOWN_PIXELS
from app.services import cache, media, photo_areas, photo_files
from app.services.errors import Conflict, Invalid, NotFound

# Below the work folder; the clean-up of the worker empties it (worker/cleanup.py).
FOLDER = "pictures"


def _area(text: str | None) -> Area | None:
    if text is None:
        return None
    try:
        return Area(**dict(zip("xywh", map(int, text.split(",")), strict=True)))
    except ValidationError as error:
        raise Invalid("the area needs a width and a height") from error


def _file(settings: Settings, job: Job, of: Literal["result", "source"]) -> tuple[str, Path]:
    """(what it is called in the cache, where it is)."""
    if of == "source":
        return job.root, media.resolve_photo(settings, job.root, job.path)
    file = settings.output_dir / job.target
    if job.status != "done" or not file.is_file():
        raise NotFound("there is no finished file of this job")
    return "output", file


def of_job(
    session: Session,
    settings: Settings,
    job_id: UUID,
    of: Literal["result", "source"],
    area_text: str | None,
) -> Path:
    job = repo.get(session, job_id)
    if job is None or job.media != "photo":
        raise NotFound("no such photo")
    area = _area(area_text)
    name, file = _file(settings, job, of)
    photo = (job.root, job.path)
    if of == "result" and photo_areas.is_judged(session, settings, photo, area):
        # The queue names its model.
        raise Conflict(photo_areas.BLIND)
    shown = None
    if area:
        scale = job.scale if of == "result" else 1
        shown = tuple(side * scale for side in area.model_dump().values())
        if max(shown[2:]) > MAX_SHOWN_PIXELS:
            raise Invalid(f"at most {MAX_SHOWN_PIXELS} pixels a side are shown at full size")
    target = cache.target(
        settings, name, str(file), file.stat(), str(shown), folder=FOLDER, suffix=".webp"
    )
    if not target.is_file():
        with cache.atomic_target(target) as partial:
            photo_files.draw(
                settings,
                file,
                partial,
                area=shown,
                max_side=None if area else MAX_SHOWN_PIXELS,
                lossless=area is not None,
            )
    return target
