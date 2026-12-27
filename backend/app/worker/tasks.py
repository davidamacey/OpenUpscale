"""Task entry points: celery -A app.worker.tasks worker -Q gpu|download."""

from __future__ import annotations

import os
from functools import cache
from uuid import UUID

from celery.signals import worker_ready

from app.config import load_settings
from app.db import make_sessions
from app.services.dispatch import CeleryDispatcher
from app.worker import grade, heartbeat, library, maintenance, originals, recover, render, upscale
from app.worker.celery_app import make_celery
from app.worker.context import Context

app = make_celery(load_settings().broker_url)


@cache
def context() -> Context:
    settings = load_settings()
    return Context(settings, make_sessions(settings))


@app.task(name="openupscale.render_round")
def render_round(round_id: str) -> None:
    try:
        render.render_round(context(), UUID(round_id))
    finally:
        grade.send_waiting(context(), CeleryDispatcher(app))


@app.task(name="openupscale.grade_round")
def grade_round(round_id: str) -> None:
    grade.grade_round(context(), UUID(round_id))


@app.task(name="openupscale.make_originals")
def make_originals(round_id: str) -> None:
    originals.make_originals(context(), UUID(round_id))


@app.task(name="openupscale.upscale_job")
def upscale_job(job_id: str) -> None:
    upscale.run_job(context(), UUID(job_id))


@app.task(name="openupscale.smoke")
def smoke() -> None:
    maintenance.smoke(context())


@app.task(name="openupscale.download")
def download() -> None:
    maintenance.download(context())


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
