"""Health, system report, engines and the background actions."""

from __future__ import annotations

from fastapi import APIRouter

from app import schemas
from app.api.deps import Config, Db, Plex, Queue
from app.services import engines, options, system

router = APIRouter(tags=["system"])


@router.get("/health")
async def health() -> dict[str, str]:
    """The process answers. Not in a thread, so it does when every thread is busy."""
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Db) -> dict[str, str]:
    """The database answers too; 503 when it does not."""
    system.check_database(db)
    return {"status": "ok"}


@router.get("/system")
def system_report(db: Db, settings: Config, plex: Plex) -> schemas.System:
    return system.report(db, settings, plex.status())


@router.get("/system/smoke")
def smoke_status(db: Db) -> schemas.Task:
    return system.task(db, "smoke")


@router.post("/system/smoke")
def smoke_start(db: Db, queue: Queue) -> schemas.Task:
    return system.start_task(db, queue, "smoke")


@router.get("/options")
def option_list(db: Db) -> schemas.Options:
    return options.listing(db)


@router.get("/engines")
def engine_list(settings: Config) -> list[schemas.Engine]:
    return engines.listing(settings)


@router.get("/engines/download")
def download_status(db: Db) -> schemas.Task:
    return system.task(db, "download")


@router.post("/engines/download")
def download_start(db: Db, queue: Queue) -> schemas.Task:
    return system.start_task(db, queue, "download")
