"""Find work that nobody is doing and queue it again: at start, then every half minute.

Left behind by a worker that was stopped, a database that was away for long, or an API that stopped between
storing work and sending it. A task delivered twice is harmless: each one claims its row before working.
Each worker takes back its own work at once, and that of another only when its lease has run out.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError

from app.models import utcnow
from app.repositories import grades, jobs, previews, rounds, scans, state
from app.repositories.lease import Gone
from app.services import queue
from app.services.dispatch import DOWNLOAD_QUEUE, GPU_QUEUE, Dispatcher
from app.services.errors import Unavailable
from app.worker import cleanup, library, model_files, uploads
from app.worker.context import Context
from app.worker.lease import EXPIRES_AFTER

LOG = logging.getLogger("openupscale.recover")
INTERRUPTED = "the worker was restarted, start it again"
EVERY_S = 30
CLEAN = "clean"
CLEAN_UPLOADS = "clean-uploads"
RETRY_S = 5
CLEAN_EVERY = timedelta(hours=1)
INDEX_EVERY = timedelta(hours=1)
# After an outage, long enough for running work to renew its lease (longer than lease.MAX_PAUSE_S).
GRACE = timedelta(minutes=1)

Sweep = Callable[[Context, Dispatcher, datetime], None]


def gone(worker: str, stale_before: datetime) -> Gone:
    return Gone(worker, stale_before, min(stale_before, utcnow() - EXPIRES_AFTER))


def gpu(context: Context, dispatcher: Dispatcher, stale_before: datetime) -> None:
    lost = gone(context.worker, stale_before)
    with context.sessions.begin() as session:
        jobs.requeue_stale(session, lost)
        previews.requeue_stale(session, lost)
        found_outputs = rounds.requeue_stale(session, lost)
        found_grades = grades.requeue_stale(session, lost)
        for kind in ("smoke", CLEAN):
            state.fail_stale_task(session, kind, lost, INTERRUPTED)
    found_originals = []
    smoke = preview = False
    if dispatcher.is_empty(GPU_QUEUE):
        # Whatever is still marked as queued was never sent, or its message was lost.
        with context.sessions() as session:
            found_originals = rounds.waiting_originals(session)
            found_outputs = rounds.waiting_outputs(session)
            preview = bool(previews.waiting_ids(session))
            found_grades = grades.waiting_ids(session)
            smoke = _is_queued(session, "smoke")
    # First: quick, and somebody may be looking.
    if preview:
        dispatcher.previews()
    for round_id in found_originals:
        dispatcher.make_originals(round_id)
    for output_id in found_outputs:
        dispatcher.render_output(output_id)
    for round_id in found_grades:
        dispatcher.grade_round(round_id)
    if smoke:
        dispatcher.smoke()
    with context.sessions() as session:
        job = jobs.any_waiting(session, "video")
    if job:
        queue.wake_card(dispatcher, context.card)


def clean_if_due(
    context: Context,
    now: datetime,
    kind: str,
    worker: str,
    clean: Callable[[Context, datetime], None],
) -> None:
    """Once an hour, by one of the workers."""
    with context.sessions.begin() as session:
        state.queue_if_due(session, kind, now - CLEAN_EVERY)
        mine = state.claim_task(session, kind, worker, now)
    if mine:
        clean(context, now)
        with context.sessions.begin() as session:
            state.update_task(session, kind, status="done", heartbeat_at=now)


def downloader(context: Context, dispatcher: Dispatcher, stale_before: datetime) -> None:
    lost = gone(library.WORKER, stale_before)
    with context.sessions.begin() as session:
        for kind in ("index", CLEAN_UPLOADS):
            state.fail_stale_task(session, kind, lost, INTERRUPTED)
        state.queue_if_due(session, "index", utcnow() - INDEX_EVERY)
        index = _is_queued(session, "index")
        scans.requeue_stale(session, stale_before)
        scan = scans.any_waiting(session)
    files = model_files.look(context, stale_before)
    uploaded = uploads.look(context, stale_before)
    if (files or index or scan or uploaded) and dispatcher.is_empty(DOWNLOAD_QUEUE):
        if files:
            dispatcher.model_files()
        if index:
            dispatcher.index_library()
        if scan:
            dispatcher.scans()
        if uploaded:
            dispatcher.uploads()


def _is_queued(session, kind: str) -> bool:
    run = state.task_run(session, kind)
    return run is not None and run.status == "queued"


def stale_before(now: datetime, started: datetime, failed: datetime | None) -> datetime:
    """Heartbeats older than this belong to nobody.

    Those from before this worker started never do. Right after an outage only those count: nobody could
    renew a lease while the database was away.
    """
    if failed and now - failed < GRACE:
        return started
    return max(started, now - EXPIRES_AFTER)


def run(
    context: Context, dispatcher: Dispatcher, sweep: Sweep, started: datetime, stop: threading.Event
) -> None:
    """Sweep until stopped. The first pass is tried until the database and the queue answer."""
    failed = None
    while not stop.is_set():
        now = utcnow()
        pause = EVERY_S
        try:
            sweep(context, dispatcher, stale_before(now, started, failed))
            if sweep is gpu:
                clean_if_due(context, now, CLEAN, context.worker, cleanup.clean)
            else:
                clean_if_due(context, now, CLEAN_UPLOADS, library.WORKER, uploads.clean)
        except (SQLAlchemyError, Unavailable, OSError):
            LOG.exception("unfinished work could not be looked up, trying again")
            failed = utcnow()
            pause = RETRY_S
        stop.wait(pause)


def start(context: Context, dispatcher: Dispatcher, sweep: Sweep) -> threading.Thread:
    # Taken here: this worker's first task may start before the thread does.
    args = (context, dispatcher, sweep, utcnow(), threading.Event())
    thread = threading.Thread(target=run, args=args, name="sweep", daemon=True)
    thread.start()
    return thread
