"""The queue as a whole: its order comes from the database, and a message only wakes the worker.

One wake-up runs one job. Whatever else waits for the card goes first: previews, rounds, grades, originals and the smoke
test each have a message of their own, and wake the queue when they are through.
"""

from __future__ import annotations

import logging
import shutil
from datetime import timedelta

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Preferences
from app.repositories import grades, previews, rounds, state
from app.repositories import jobs as repo
from app.services.dispatch import GPU_QUEUE, Dispatcher
from app.services.errors import Unavailable
from app.services.options import GPU_WORKER

LOG = logging.getLogger("openupscale.queue")
PAUSED = "the queue is paused"
# Finished jobs that say how long a waiting one will take.
RECENT = 200


def free_disk_gb(settings: Settings) -> float:
    return round(shutil.disk_usage(settings.output_dir).free / 1e9, 1)


def hold(session: Session, settings: Settings) -> str | None:
    """Why no job starts now, for people; None when the next one can."""
    wanted = state.preferences(session)
    if wanted.queue_paused:
        return PAUSED
    free = free_disk_gb(settings)
    if free < wanted.min_free_disk_gb:
        return (
            f"waiting for space: {free:g} GB are free in the output folder, "
            f"and {wanted.min_free_disk_gb} GB are to stay free"
        )
    return _low_memory(session, wanted)


def _low_memory(session: Session, wanted: Preferences) -> str | None:
    """Other programs may use the card too. The worker sees one card, and reports it with its heartbeat."""
    worker = state.worker(session, GPU_WORKER) if wanted.min_free_gpu_mb else None
    if worker is None or not worker.gpus:
        return None
    card = worker.gpus[0]
    free = card["memory_total_mb"] - card["memory_used_mb"]
    if free >= wanted.min_free_gpu_mb:
        return None
    return (
        f"waiting for the graphics card: {free / 1024:.1f} GB of its memory are free, "
        f"and a job starts from {wanted.min_free_gpu_mb / 1024:g} GB"
    )


def goes_first(session: Session) -> bool:
    """Something with a message of its own waits for the card."""
    smoke = state.task_run(session, "smoke")
    return bool(
        previews.waiting_ids(session)
        or rounds.waiting_ids(session)
        or rounds.waiting_originals(session)
        or grades.waiting_ids(session)
        or (smoke and smoke.status == "queued")
    )


def wake(session: Session, dispatcher: Dispatcher) -> None:
    """Without a broker the worker's sweep does this a little later."""
    if not repo.waiting(session):
        return
    try:
        if dispatcher.is_empty(GPU_QUEUE):
            dispatcher.next_job()
    except Unavailable:
        LOG.warning("the queue could not be woken; the worker's next sweep will")


def _time_left(session: Session) -> int | None:
    """Of the waiting jobs, from finished ones with the same model and height; unknown if one has none."""
    times: dict[tuple[str, int], list[timedelta]] = {}
    for engine, height, started, finished in repo.recent_times(session, RECENT):
        times.setdefault((engine, height), []).append(finished - started)
    total = timedelta()
    for engine, height, number in repo.waiting_by_recipe(session):
        known = times.get((engine, height))
        if not known:
            return None
        total += number * sum(known, timedelta()) / len(known)
    return round(total.total_seconds())


def report(session: Session, settings: Settings) -> schemas.Queue:
    waiting = repo.waiting(session)
    return schemas.Queue(
        paused=state.preferences(session).queue_paused,
        hold=hold(session, settings),
        waiting=waiting,
        waiting_s=_time_left(session) if waiting else None,
        free_disk_gb=free_disk_gb(settings),
    )


def pause(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.QueueRequest
) -> schemas.Queue:
    state.preferences(session, lock=True).queue_paused = request.paused
    session.commit()
    if not request.paused:
        wake(session, dispatcher)
    return report(session, settings)
