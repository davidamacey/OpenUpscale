"""Upscale one job's file. The result appears in the output folder only if the job was not cancelled.

openupscale.sh writes into a staging folder of its own; the finished file is moved to its place while
the job's row is locked, the same lock a cancel takes.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from uuid import UUID

from app.repositories import jobs as repo
from app.services import media
from app.services.errors import ServiceError
from app.worker import process
from app.worker.context import Context

JOB_TIMEOUT_S = 48 * 3600
CHECK_EVERY_S = 1.0


def _cancel_check(context: Context, job_id: UUID):
    last = [0.0, False]

    def cancelled() -> bool:
        if time.monotonic() - last[0] >= CHECK_EVERY_S:
            with context.sessions() as session:
                last[:] = [time.monotonic(), repo.status(session, job_id) != "running"]
        return last[1]

    return cancelled


def _close(context: Context, job_id: UUID, status: str, log: str, publish=None) -> None:
    """Finish a job that is still running; a cancelled one keeps its status and publishes nothing."""
    with context.sessions.begin() as session:
        job = repo.get(session, job_id, lock=True)
        job.log = log
        if job.status != "running":
            return
        if publish:
            publish()
        job.status = status


def run_job(context: Context, job_id: UUID) -> None:
    with context.sessions.begin() as session:
        if not repo.claim(session, job_id):
            return
        job = repo.get(session, job_id)
    settings = context.settings
    staging = settings.output_dir / ".staging" / str(job_id)
    final = settings.output_dir / job.target
    try:
        if final.exists():
            _close(context, job_id, "done", f"skip (already done): {job.target}")
            return
        source = media.resolve_video(settings, job.root, job.path)
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)

        def progress(log: str) -> None:
            with context.sessions.begin() as session:
                repo.set_log(session, job_id, log)

        done = process.run(
            [
                str(settings.openupscale), "upscale", str(source), "-o", str(staging),
                "--height", str(job.height), "--motion", job.motion, "--model", job.engine,
            ],
            timeout_s=JOB_TIMEOUT_S,
            env={"MODEL_STORE_DIR": str(settings.model_store_dir)},
            should_stop=_cancel_check(context, job_id),
            on_log=progress,
        )  # fmt: skip
        made = staging / f"{Path(source).stem}.{job.height}p.mkv"
        if done.ok and made.is_file():
            final.parent.mkdir(parents=True, exist_ok=True)
            _close(context, job_id, "done", done.log, publish=lambda: made.replace(final))
        else:
            _close(context, job_id, "failed", done.log)
    except (ServiceError, OSError) as error:
        _close(context, job_id, "failed", str(error))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
