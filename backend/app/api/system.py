"""Health, system report, engines and the background actions."""

from __future__ import annotations

from fastapi import APIRouter

from app import schemas
from app.api.deps import Config, Db, Plex, Queue
from app.services import cards, engines, model_files, options, queue, system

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


@router.put("/system/gpus/{index}")
def switch_gpu(index: int, request: schemas.GpuRequest, db: Db, waiting: Queue) -> schemas.Gpu:
    card = cards.switch(db, index, request.enabled)
    if card.enabled:
        queue.wake(db, waiting)
    return card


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
def engine_list(db: Db, settings: Config) -> list[schemas.Engine]:
    return engines.listing(db, settings)


@router.post("/engines/download")
def download_suggested(db: Db, settings: Config, queue: Queue) -> list[schemas.Engine]:
    return model_files.download_suggested(db, settings, queue)


@router.post("/engines/{engine_id}/download")
def download_engine(engine_id: str, db: Db, settings: Config, queue: Queue) -> schemas.Engine:
    return model_files.download(db, settings, queue, engine_id)


@router.post("/engines/{engine_id}/verify")
def verify_engine(engine_id: str, db: Db, settings: Config, queue: Queue) -> schemas.Engine:
    return model_files.verify(db, settings, queue, engine_id)


@router.delete("/engines/{engine_id}/weights")
def remove_engine(engine_id: str, db: Db, settings: Config, queue: Queue) -> schemas.Engine:
    return model_files.remove(db, settings, queue, engine_id)
