"""Upscale one job's file. The result appears in the output folder only if the job was not cancelled.

openupscale.sh writes into a staging folder of its own; the finished file is moved to its place while
the job's row is locked, the same lock a cancel takes.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas
from app.models import Job, utcnow
from app.repositories import jobs as repo
from app.repositories import library
from app.services import cards, media, queue
from app.services.errors import ServiceError
from app.worker import process, progress
from app.worker.context import Context
from app.worker.excerpts import clean_args, output_args
from app.worker.lease import Lease, closed_on_error, stored, tried

JOB_TIMEOUT_S = 48 * 3600
SKIPPED = "skipped: this file was already there"
BIG_ALREADY = "the video has this height or width already: choose a larger one"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"


# Said about a video that was finished all the same, by runner/decode.py and by check_result in scripts/place.sh.
DAMAGED = re.compile(r"^WARNING: (\d+ damaged packets? w.*)$", re.MULTILINE)
MISSING = re.compile(r"^note: (\d+ of \d+ pictures are missing)$", re.MULTILINE)


def _loss(log: str) -> str | None:
    """What the finished video lacks, for its note."""
    if damaged := DAMAGED.search(log):
        return f"the source is damaged: {damaged[1]}"
    missing = MISSING.search(log)
    return missing and missing[1]


def _reason(log: str) -> str:
    """The script's first complaint; the ones after it only count failures."""
    lines = [line.strip() for line in log.splitlines() if line.strip()]
    said = (line.removeprefix("error: ") for line in lines if line.startswith("error: "))
    return next(said, lines[-1] if lines else "no reason was given")


def _fell_back(log: str) -> str | None:
    """The script's word that the file has another codec than was asked for (note_codec in scripts/output.sh)."""
    said = (line.removeprefix("note: ") for line in log.splitlines())
    return next((line for line in said if line.startswith("this card has no AV1 encoder")), None)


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

    A cancelled one keeps its status and publishes nothing; one that waits again or that another worker took over is
    left alone. The move and the commit are not one step, so a
    second try finds the file moved, and takes it back if the job was cancelled in between.
    """
    published = False

    def write(session: Session) -> None:
        nonlocal published
        row = repo.get(session, job.public_id, lock=True)
        if row.worker != context.worker or row.status == "queued":
            return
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
        tried(
            context,
            lambda s: repo.set_progress(s, job.public_id, context.worker, log=log, **found),
            None,
        )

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
    lease = Lease(context, lambda s, now: repo.renew(s, job.public_id, context.worker, now))
    done = process.run(
        [
            str(settings.openupscale), "upscale", str(source), "-o", str(staging),
            "--height", str(job.height), "--motion", job.motion, "--model", job.engine,
            *output_args(written), "--aspect", job.aspect, *clean_args(job.cleanup),
        ],
        timeout_s=JOB_TIMEOUT_S,
        env={"MODEL_STORE_DIR": str(settings.model_store_dir)},
        should_stop=lease.lost,
        on_log=_reporter(context, job),
    )  # fmt: skip
    made = staging / f"{Path(source).stem}.{job.height}p.{written.container}"
    if done.ok and made.is_file():
        final.parent.mkdir(parents=True, exist_ok=True)
        notes = [_loss(done.log), _fell_back(done.log)]
        said = "; ".join(note for note in notes if note)
        _close(context, job, "done", done.log, made, final, said or None)
    else:
        big = done.ok and "lines already" in done.log
        _close(context, job, "failed", done.log, note=BIG_ALREADY if big else None)


def _claim(context: Context) -> UUID | None:
    """The next job for this card, unless something keeps the queue or goes before it."""

    without = stored(context, lambda s: cards.too_large(s, context.card))

    def ready(session: Session) -> bool:
        return (
            not queue.goes_first(session, without)
            and queue.blocked(session, context.settings, "video") is None
        )

    if not stored(context, ready):
        return None
    return stored(
        context, lambda s: repo.claim_next(s, context.worker, context.card, utcnow(), without)
    )


def run_next(context: Context) -> bool:
    """Run the first job of the queue. False when none was started."""
    job_id = _claim(context)
    if job_id is None:
        return False
    job = stored(context, lambda s: repo.get(s, job_id))
    # This worker's own: another one may start on the job before this one has cleaned up.
    staging = context.settings.output_dir / ".staging" / f"{job_id}.{context.worker}"
    try:
        with closed_on_error(lambda: _close(context, job, "failed", UNEXPECTED)):
            try:
                _upscale(context, job, staging)
            except (ServiceError, OSError) as error:
                _close(context, job, "failed", str(error))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return True
