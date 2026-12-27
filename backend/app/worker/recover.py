"""On start, pick up what a stopped worker left behind.

There is one GPU worker and one download worker, so anything marked running at start was interrupted.
A task delivered twice is harmless: each one claims its row before working.
"""

from __future__ import annotations

from app.repositories import grades, jobs, rounds, state
from app.services.dispatch import Dispatcher
from app.worker import grade
from app.worker.context import Context

INTERRUPTED = "the worker was restarted, start it again"


def gpu(context: Context, dispatcher: Dispatcher) -> None:
    with context.sessions.begin() as session:
        jobs.requeue_running(session)
        rounds.requeue_running_outputs(session)
        grades.requeue_running(session)
        state.fail_live_task(session, "smoke", INTERRUPTED)
        waiting_rounds = rounds.rendering_ids(session)
        waiting_jobs = jobs.queued_ids(session)
    for round_id in waiting_rounds:
        dispatcher.render_round(round_id)
    for job_id in waiting_jobs:
        dispatcher.upscale_job(job_id)
    grade.send_waiting(context, dispatcher)


def downloader(context: Context) -> None:
    with context.sessions.begin() as session:
        state.fail_live_task(session, "download", INTERRUPTED)
