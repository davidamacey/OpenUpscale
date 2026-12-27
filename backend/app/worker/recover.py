"""Find work that nobody is doing and queue it again: at start, then every half minute.

Left behind by a worker that was stopped, a database that was away for long, or an API that stopped between
storing work and sending it. A task delivered twice is harmless: each one claims its row before working.
There is one GPU worker and one download worker, and each sweeps its own work.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError

from app.models import utcnow
from app.repositories import grades, jobs, previews, rounds, state
from app.services.dispatch import DOWNLOAD_QUEUE, GPU_QUEUE, Dispatcher
from app.services.errors import Unavailable
from app.services.options import GPU_WORKER
from app.worker import cleanup, model_files
from app.worker.context import Context
from app.worker.lease import EXPIRES_AFTER

LOG = logging.getLogger("openupscale.recover")
INTERRUPTED = "the worker was restarted, start it again"
EVERY_S = 30
RETRY_S = 5
CLEAN_EVERY = timedelta(hours=1)
INDEX_EVERY = timedelta(hours=1)
# After an outage, long enough for running work to renew its lease (longer than lease.MAX_PAUSE_S).
GRACE = timedelta(minutes=1)

Sweep = Callable[[Context, Dispatcher, datetime], None]


def gpu(context: Context, dispatcher: Dispatcher, stale_before: datetime) -> None:
    with context.sessions.begin() as session:
        jobs.requeue_stale(
            session, GPU_WORKER, stale_before, min(stale_before, utcnow() - EXPIRES_AFTER)
        )
        previews.requeue_stale(session, stale_before)
        found_rounds = rounds.requeue_stale(session, stale_before)
        found_grades = grades.requeue_stale(session, stale_before)
        state.fail_stale_task(session, "smoke", stale_before, INTERRUPTED)
    found_originals = []
    smoke = job = preview = False
    if dispatcher.is_empty(GPU_QUEUE):
        # Whatever is still marked as queued was never sent, or its message was lost.
        with context.sessions() as session:
            found_originals = rounds.waiting_originals(session)
            found_rounds = rounds.waiting_ids(session)
            job = jobs.waiting(session) > 0
            preview = bool(previews.waiting_ids(session))
            found_grades = grades.waiting_ids(session)
            smoke = _is_queued(session, "smoke")
    # First: quick, and somebody may be looking.
    if preview:
        dispatcher.previews()
    for round_id in found_originals:
        dispatcher.make_originals(round_id)
    for round_id in found_rounds:
        dispatcher.render_round(round_id)
    for round_id in found_grades:
        dispatcher.grade_round(round_id)
    if smoke:
        dispatcher.smoke()
    if job:
        dispatcher.next_job()


def downloader(context: Context, dispatcher: Dispatcher, stale_before: datetime) -> None:
    with context.sessions.begin() as session:
        state.fail_stale_task(session, "index", stale_before, INTERRUPTED)
        state.queue_if_due(session, "index", utcnow() - INDEX_EVERY)
        index = _is_queued(session, "index")
    files = model_files.look(context, stale_before)
    if (files or index) and dispatcher.is_empty(DOWNLOAD_QUEUE):
        if files:
            dispatcher.model_files()
        if index:
            dispatcher.index_library()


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
    failed = cleaned = None
    while not stop.is_set():
        now = utcnow()
        pause = EVERY_S
        try:
            sweep(context, dispatcher, stale_before(now, started, failed))
            if sweep is gpu and (cleaned is None or now - cleaned > CLEAN_EVERY):
                cleanup.clean(context, now)
                cleaned = now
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
