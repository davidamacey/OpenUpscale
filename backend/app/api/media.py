"""Browse the mounted media."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app import schemas
from app.api.deps import Config
from app.services import media, probe

router = APIRouter(prefix="/media", tags=["media"])
PathText = Annotated[str, Query(max_length=4096)]


@router.get("/roots")
def media_roots(settings: Config) -> list[str]:
    return media.roots(settings)


@router.get("/browse")
def browse(
    settings: Config,
    root: str,
    path: PathText = "",
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> schemas.Page[schemas.MediaEntry]:
    return media.browse(settings, root, path, cursor, limit)


@router.get("/info")
def info(settings: Config, root: str, path: PathText) -> schemas.MediaInfo:
    return probe.media_info(media.resolve_video(settings, root, path))
