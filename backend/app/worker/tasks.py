"""Task entry points: celery -A app.worker.tasks worker -Q gpu,gpu<card>|download."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache, partial, wraps
from uuid import UUID

from celery import current_task
from celery.signals import worker_ready
from celery.worker.consumer import Consumer

from app.config import load_settings
from app.db import make_sessions
from app.services import queue
from app.services.dispatch import CeleryDispatcher
from app.worker import (
    admission,
    grade,
    heartbeat,
    library,
    maintenance,
    model_files,
    originals,
    photos,
    previews,
    recover,
    render,
    room,
    source_scan,
    uploads,
    upscale,
)
from app.worker.celery_app import make_celery
from app.worker.context import Context

app = make_celery(load_settings().broker_url)


@cache
def context() -> Context:
    settings = load_settings()
    return Context(settings, make_sessions(settings))


def _wake() -> None:
    with context().sessions() as session:
        queue.wake(session, CeleryDispatcher(app))


def _on_card(work: Callable[..., None]) -> Callable[..., None]:
    """Runs work when the card may take it, and otherwise stops taking messages: another card gets the next."""

    @wraps(work)
    def run(*args: str) -> None:
        with admission.admitted(context()) as may:
            if may:
                work(*args)
        if not may and (hostname := current_task.request.hostname):
            admission.take_messages(app, context(), hostname, wanted=False)

    return run


@contextmanager
def _before_jobs() -> Iterator[None]:
    """For what goes before the jobs: they have stood aside for it, so call them afterwards. Previews are the
    first of all: somebody is waiting for them."""
    try:
        previews.run_waiting(context())
        room.hand_on_previews(context(), CeleryDispatcher(app))
        yield
    finally:
        _wake()


@app.task(name="openupscale.render_output")
@_on_card
def render_output(output_id: str) -> None:
    with _before_jobs():
        dispatcher = CeleryDispatcher(app)
        try:
            if room.output_fits(context(), dispatcher, UUID(output_id)):
                render.render_output(context(), UUID(output_id))
        finally:
            grade.send_waiting(context(), dispatcher)


@app.task(name="openupscale.grade_round")
@_on_card
def grade_round(round_id: str) -> None:
    with _before_jobs():
        grade.grade_round(context(), UUID(round_id))


@app.task(name="openupscale.make_originals")
@_on_card
def make_originals(round_id: str) -> None:
    with _before_jobs():
        originals.make_originals(context(), UUID(round_id))


@app.task(name="openupscale.previews")
@_on_card
def make_previews() -> None:
    with _before_jobs():
        """Nothing else to do."""


@app.task(name="openupscale.next_job")
@_on_card
def next_job() -> None:
    # One that is held back does not wake itself again: the sweep asks every half minute.
    if upscale.run_next(context()):
        _wake()


@app.task(name="openupscale.smoke")
@_on_card
def smoke() -> None:
    with _before_jobs():
        maintenance.smoke(context())


@app.task(name="openupscale.model_files")
def run_model_files() -> None:
    model_files.run_waiting(context())


@app.task(name="openupscale.index_library")
def index_library() -> None:
    library.index(context())


@app.task(name="openupscale.scans")
def run_scans() -> None:
    source_scan.run_waiting(context())


@app.task(name="openupscale.uploads")
def check_uploads() -> None:
    uploads.run_waiting(context())


@worker_ready.connect
def on_ready(sender: Consumer, **_: object) -> None:
    # Celery only logs an error raised here, so whatever can fail runs in a thread that tries again.
    if os.environ.get("WORKER_ROLE") == "download":
        recover.start(context(), CeleryDispatcher(app), recover.downloader)
        return
    heartbeat.start(context(), partial(admission.look, app, context(), sender.hostname))
    recover.start(context(), CeleryDispatcher(app), recover.gpu)
    photos.start(context())
