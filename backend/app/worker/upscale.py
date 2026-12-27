"""Upscale one job's file. The result appears in the output folder only if the job was not cancelled.

openupscale.sh writes into a staging folder of its own; the finished file is moved to its place while
the job's row is locked, the same lock a cancel takes.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas
from app.models import Job, utcnow
from app.repositories import jobs as repo
from app.repositories import library, state
from app.services import media, queue
from app.services.errors import ServiceError
from app.services.options import GPU_WORKER
from app.worker import heartbeat, process, progress
from app.worker.context import Context
from app.worker.lease import Lease, closed_on_error, stored, tried

JOB_TIMEOUT_S = 48 * 3600
SKIPPED = "skipped: this file was already there"
BIG_ALREADY = "the video has this height or width already: choose a larger one"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"


def _reason(log: str) -> str:
    """The script's first complaint; the ones after it only count failures."""
    lines = [line.strip() for line in log.splitlines() if line.strip()]
    said = (line.removeprefix("error: ") for line in lines if line.startswith("error: "))
    return next(said, lines[-1] if lines else "no reason was given")


def _close(
    context: Context,
    job: Job,
    status: str,
    log: str,
    made: Path | None = None,
    final: Path | None = None,
    note: str | None = None,
) -> None:
    """Finish a job that is still running, and move the file it made to its place.

    A cancelled one keeps its status and publishes nothing. The move and the commit are not one step, so a
    second try finds the file moved, and takes it back if the job was cancelled in between.
    """
    published = False

    def write(session: Session) -> None:
        nonlocal published
        row = repo.get(session, job.public_id, lock=True)
        row.log = log
        if row.status == "running":
            row.note = note or (_reason(log) if status == "failed" else None)
            if made and final and not published:
                # Never over a file that is there.
                if final.exists():
                    row.note = SKIPPED
                else:
                    row.output_bytes = made.stat().st_size
                    made.replace(final)
                    published = True
            row.status, row.heartbeat_at, row.finished_at = status, None, utcnow()
            if status == "done":
                library.was_upscaled(session, row.root, row.path)
        elif row.status == "cancelled":
            # Says that the job can be tried again.
            row.heartbeat_at = None
            if published:
                row.output_bytes = None
                final.unlink(missing_ok=True)

    stored(context, write)


def _reporter(context: Context, job: Job) -> Callable[[str], None]:
    """Stores what the script prints and how far it is, when that has changed."""
    before = ""

    def report(log: str) -> None:
        nonlocal before
        if log == before:
            return
        before = log
        found = asdict(progress.read(log))
        tried(context, lambda s: repo.set_progress(s, job.public_id, log=log, **found), None)

    return report


def _upscale(context: Context, job: Job, staging: Path) -> None:
    settings = context.settings
    final = settings.output_dir / job.target
    if final.exists():
        _close(context, job, "done", "", note=SKIPPED)
        return
    source = media.resolve_video(settings, job.root, job.path)
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    written = schemas.OutputSettings(**job.output_settings)
    lease = Lease(context, lambda s, now: repo.renew(s, job.public_id, now))
    done = process.run(
        [
            str(settings.openupscale), "upscale", str(source), "-o", str(staging),
            "--height", str(job.height), "--motion", job.motion, "--model", job.engine,
            "--codec", written.codec, "--quality", written.quality, "--bits", str(written.bit_depth),
            "--container", written.container, "--audio", written.audio,
        ],
        timeout_s=JOB_TIMEOUT_S,
        env={"MODEL_STORE_DIR": str(settings.model_store_dir)},
        should_stop=lease.lost,
        on_log=_reporter(context, job),
    )  # fmt: skip
    made = staging / f"{Path(source).stem}.{job.height}p.{written.container}"
    if done.ok and made.is_file():
        final.parent.mkdir(parents=True, exist_ok=True)
        _close(context, job, "done", done.log, made, final)
    else:
        big = done.ok and "lines already" in done.log
        _close(context, job, "failed", done.log, note=BIG_ALREADY if big else None)


def _claim(context: Context) -> UUID | None:
    """The next job, unless something keeps the queue or goes before it."""

    def ready(session: Session) -> bool:
        return not queue.goes_first(session) and queue.hold(session, context.settings) is None

    if stored(context, lambda s: state.preferences(s).min_free_gpu_mb):
        # The last report may still count the job that has just ended.
        heartbeat.beat(context)
    if not stored(context, ready):
        return None
    return stored(context, lambda s: repo.claim_next(s, GPU_WORKER, utcnow()))


def run_next(context: Context) -> bool:
    """Run the first job of the queue. False when none was started."""
    job_id = _claim(context)
    if job_id is None:
        return False
    job = stored(context, lambda s: repo.get(s, job_id))
    staging = context.settings.output_dir / ".staging" / str(job_id)
    try:
        with closed_on_error(lambda: _close(context, job, "failed", UNEXPECTED)):
            try:
                _upscale(context, job, staging)
            except (ServiceError, OSError) as error:
                _close(context, job, "failed", str(error))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return True
