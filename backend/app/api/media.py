"""Browse the mounted media."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app import schemas
from app.api.deps import Config, Db, Plex, Queue
from app.services import gallery, library, media, probe, scans, system

router = APIRouter(prefix="/media", tags=["media"])
PathText = Annotated[str, Query(max_length=4096)]


@router.get("/roots")
def media_roots(settings: Config) -> list[str]:
    return media.roots(settings)


@router.get("/browse")
def browse(
    settings: Config,
    plex: Plex,
    root: str,
    path: PathText = "",
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> schemas.Page[schemas.MediaEntry]:
    return gallery.browse(settings, plex, root, path, cursor, limit)


@router.get("/search")
def search(
    db: Db, plex: Plex, query: Annotated[schemas.MediaQuery, Query()]
) -> schemas.Page[schemas.MediaHit]:
    return library.search(db, plex, query)


@router.get("/index")
def index_status(db: Db) -> schemas.Task:
    return system.task(db, "index")


@router.post("/index")
def index_start(db: Db, queue: Queue) -> schemas.Task:
    """It also runs by itself every hour."""
    return system.start_task(db, queue, "index")


@router.get("/info")
def info(settings: Config, root: str, path: PathText) -> schemas.MediaInfo:
    return probe.media_info(media.resolve_video(settings, root, path))


@router.get("/scan")
def scan_status(db: Db, settings: Config, root: str, path: PathText) -> schemas.MediaScan:
    return scans.get(db, settings, root, path)


@router.post("/scan")
def scan_start(
    request: schemas.ScanRequest, db: Db, settings: Config, queue: Queue
) -> schemas.MediaScan:
    """Measure a video in the background, to suggest settings for it."""
    return scans.start(db, settings, queue, request)


@router.get(
    "/thumb",
    response_class=FileResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}, "image/webp": {}}}},
)
def thumb(settings: Config, plex: Plex, root: str, path: PathText) -> FileResponse:
    image = gallery.thumbnail(settings, plex, root, path)
    return FileResponse(
        image.path,
        media_type=image.media_type,
        headers={
            "Cache-Control": f"private, max-age={image.max_age_s}",
            "X-Content-Type-Options": "nosniff",
        },
    )
