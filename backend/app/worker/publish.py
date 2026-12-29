"""The end of a job, for videos and photos: the finished file appears in the output folder only if the job was not
cancelled. It is moved while the job's row is locked, the same lock a cancel takes."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Job, utcnow
from app.repositories import jobs as repo
from app.repositories import library
from app.worker.context import Context
from app.worker.lease import stored

SKIPPED = "skipped: this file was already there"


def close(
    context: Context,
    job: Job,
    status: str,
    log: str,
    made: Path | None = None,
    final: Path | None = None,
    note: str | None = None,
    **found: str | int | None,
) -> None:
    """Finish a job that is still running, and move the file it made to its place. Found: what else is known now.

    A cancelled one keeps its status and publishes nothing; one that waits again or that another worker took over is
    left alone. The move and the commit are not one step, so a second try finds the file moved, and takes it back if
    the job was cancelled in between.
    """
    published = False

    def write(session: Session) -> None:
        nonlocal published
        row = repo.get(session, job.public_id, lock=True)
        if row.worker != context.worker or row.status == "queued":
            return
        row.log = log
        if row.status == "running":
            row.note = note
            if made and final and not published:
                # Never over a file that is there.
                if final.exists():
                    row.note = SKIPPED
                else:
                    row.output_bytes = made.stat().st_size
                    made.replace(final)
                    published = True
            for name, value in found.items():
                setattr(row, name, value)
            row.status, row.heartbeat_at, row.finished_at = status, None, utcnow()
            if status == "done" and row.media == "video":
                library.was_upscaled(session, row.root, row.path)
        elif row.status == "cancelled":
            # Says that the job can be tried again.
            row.heartbeat_at = None
            if published:
                row.output_bytes = None
                final.unlink(missing_ok=True)

    stored(context, write)
