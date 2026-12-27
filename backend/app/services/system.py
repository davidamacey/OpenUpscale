"""GPU and folder report, and the two background actions (GPU smoke test, weight download)."""

from __future__ import annotations

import os
import shutil
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import TaskRun, utcnow
from app.repositories import state
from app.services import media, weights
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Unavailable
from app.services.options import GPU_WORKER
from app.services.plex import Status
from app.services.wire import aware

ONLINE_WITHIN = timedelta(seconds=60)


def check_database(session: Session) -> None:
    state.ping(session)


def report(session: Session, settings: Settings, plex: Status) -> schemas.System:
    worker = state.worker(session, GPU_WORKER)
    online = worker is not None and utcnow() - aware(worker.seen_at) < ONLINE_WITHIN
    paths = {
        **settings.media_roots(),
        "output": settings.output_dir,
        "models": settings.model_store_dir,
        "work": settings.work_dir,
    }
    folders = [
        schemas.Folder(
            name=name,
            path=str(path),
            writable=os.access(path, os.W_OK),
            free_gb=round(shutil.disk_usage(path).free / 1e9, 1),
            empty=media.is_empty(path),
        )
        for name, path in paths.items()
        if path.is_dir()
    ]
    gpus = [schemas.Gpu(**gpu) for gpu in worker.gpus] if online else []
    return schemas.System(
        version=(settings.repo_root / "VERSION").read_text().strip(),
        gpus=gpus,
        folders=folders,
        worker_online=online,
        plex=plex,
        grading=weights.grading(settings),
    )


def task(session: Session, kind: str) -> schemas.Task:
    run = state.task_run(session, kind)
    if run is None:
        return schemas.Task(status="idle")
    return schemas.Task(status=run.status, log=run.log)


def start_task(session: Session, dispatcher: Dispatcher, kind: str) -> schemas.Task:
    """Queue the action unless it is already queued or running. kind: smoke, download or index."""
    run = state.task_run(session, kind, lock=True)
    if run and run.status in ("queued", "running"):
        return schemas.Task(status=run.status, log=run.log)
    if run is None:
        run = TaskRun(kind=kind)
        state.add_task_run(session, run)
    run.status, run.log = "queued", ""
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("that action was started at the same moment") from error
    try:
        {
            "smoke": dispatcher.smoke,
            "download": dispatcher.download,
            "index": dispatcher.index_library,
        }[kind]()
    except Unavailable:
        run.status, run.log = "failed", "the job queue was not reachable"
        session.commit()
        raise
    return schemas.Task(status="queued")
