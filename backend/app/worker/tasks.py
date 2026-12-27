"""Task entry points: celery -A app.worker.tasks worker -Q gpu|download."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from uuid import UUID

from celery.signals import worker_ready

from app.config import load_settings
from app.db import make_sessions
from app.services import queue
from app.services.dispatch import CeleryDispatcher
from app.worker import (
    grade,
    heartbeat,
    library,
    maintenance,
    model_files,
    originals,
    previews,
    recover,
    render,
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


@contextmanager
def _before_jobs() -> Iterator[None]:
    """For what goes before the jobs: they have stood aside for it, so call them afterwards. Previews are the
    first of all: somebody is waiting for them."""
    try:
        previews.run_waiting(context())
        yield
    finally:
        _wake()


@app.task(name="openupscale.render_round")
def render_round(round_id: str) -> None:
    with _before_jobs():
        try:
            render.render_round(context(), UUID(round_id))
        finally:
            grade.send_waiting(context(), CeleryDispatcher(app))


@app.task(name="openupscale.grade_round")
def grade_round(round_id: str) -> None:
    with _before_jobs():
        grade.grade_round(context(), UUID(round_id))


@app.task(name="openupscale.make_originals")
def make_originals(round_id: str) -> None:
    with _before_jobs():
        originals.make_originals(context(), UUID(round_id))


@app.task(name="openupscale.previews")
def make_previews() -> None:
    with _before_jobs():
        """Nothing else to do."""


@app.task(name="openupscale.next_job")
def next_job() -> None:
    # One that is held back does not wake itself again: the sweep asks every half minute.
    if upscale.run_next(context()):
        _wake()


@app.task(name="openupscale.smoke")
def smoke() -> None:
    with _before_jobs():
        maintenance.smoke(context())


@app.task(name="openupscale.model_files")
def run_model_files() -> None:
    model_files.run_waiting(context())


@app.task(name="openupscale.index_library")
def index_library() -> None:
    library.index(context())


@worker_ready.connect
def on_ready(**_: object) -> None:
    # Celery only logs an error raised here, so whatever can fail runs in a thread that tries again.
    if os.environ.get("WORKER_ROLE") == "download":
        recover.start(context(), CeleryDispatcher(app), recover.downloader)
        return
    heartbeat.start(context())
    recover.start(context(), CeleryDispatcher(app), recover.gpu)
