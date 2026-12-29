"""Render a blind round, one version at a time and on every card that is free (excerpts.py)."""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Clip, Output, Round, utcnow
from app.repositories import rounds as repo
from app.services import weights
from app.services.errors import ServiceError
from app.services.rounds import original_path, review_path
from app.worker import excerpts, process
from app.worker.context import Context
from app.worker.lease import Lease, alone_in, closed_on_error, stored

LOG = logging.getLogger("openupscale.render")
WAIT_S = 1.0
# Shown in the browser before the round is scored: it says what happened, never to which version.
UNREADABLE = "a source clip could not be read"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"


def render_output(context: Context, output_id: UUID) -> None:
    """One version of one clip. The clip is cut by whoever comes first, and the last version ends the round."""
    if not stored(context, lambda s: repo.claim_output(s, output_id, context.worker, utcnow())):
        return
    round_, clip, output = stored(context, lambda s: repo.output_place(s, output_id))
    lease = Lease(context, lambda s, now: repo.renew_output(s, output.id, context.worker, now))
    context = replace(context, should_stop=lease.lost)
    folder = context.settings.work_dir / "rounds" / str(round_.public_id) / str(clip.public_id)

    def close(error: str | None) -> None:
        stored(context, lambda s: end_output(context, s, round_, output, error))

    with closed_on_error(lambda: close(UNEXPECTED)):
        try:
            excerpt = _excerpt(context, round_, clip, folder)
            error = _make(context, round_, excerpt, output, folder) if excerpt else UNREADABLE
        except process.Stopped:
            LOG.info("round %s was cancelled", round_.public_id)
            return
        close(error)


def _excerpt(context: Context, round_: Round, clip: Clip, folder: Path) -> excerpts.Excerpt | None:
    """The clip cut from its source, once for all its versions. None when it cannot be read."""
    try:
        return _cut_once(context, round_, clip, folder)
    except (excerpts.RenderError, ServiceError, OSError, KeyError, StopIteration, ValueError):
        LOG.exception("cannot cut clip %s", clip.public_id)
        return None


def _cut_once(context: Context, round_: Round, clip: Clip, folder: Path) -> excerpts.Excerpt:
    folder.mkdir(parents=True, exist_ok=True)
    kept = folder / "source" / "excerpt.json"
    while True:
        with alone_in(folder) as alone:
            if kept.is_file():
                return excerpts.Excerpt.load(kept)
            if alone:
                excerpt = _cut(context, round_, clip, folder)
                excerpt.save(kept)
                return excerpt
        if context.should_stop():
            raise process.Stopped("while another worker cuts the clip")
        time.sleep(WAIT_S)


def _cut(context: Context, round_: Round, clip: Clip, folder: Path) -> excerpts.Excerpt:
    excerpt = excerpts.cut_excerpt(context, clip, round_.motion, folder)
    stored(context, lambda s: repo.set_frame_rate(s, clip.id, float(excerpt.rate)))
    if clip.original_status == "queued":
        keep_original(context, round_, clip, excerpt)
    return excerpt


def keep_original(context: Context, round_: Round, clip: Clip, excerpt: excerpts.Excerpt) -> None:
    """A round can be judged without it, so a failure is only noted."""
    status = "failed"
    try:
        excerpts.make_original(
            context, excerpt, original_path(context.settings, round_.public_id, clip.public_id)
        )
        status = "done"
    except (excerpts.RenderError, OSError):
        LOG.exception("no original of clip %s", clip.public_id)
    stored(context, lambda s: repo.set_original(s, clip.id, status))


def _make(
    context: Context, round_: Round, excerpt: excerpts.Excerpt, output: Output, folder: Path
) -> str | None:
    """Why it failed, or None."""
    try:
        made = excerpts.render_engine(
            context,
            excerpt,
            output.engine,
            round_.height,
            folder / f"{output.public_id}.{context.worker}",
        )
        target = review_path(context.settings, round_.public_id, output.public_id)
        excerpts.review_copy(context, excerpt, made.file, target)
    except excerpts.RenderError as error:
        LOG.exception("output %s failed", output.public_id)
        return error.reason
    except OSError:
        LOG.exception("output %s failed", output.public_id)
        return excerpts.NOT_MADE
    return None


def end_output(
    context: Context, session: Session, round_: Round, output: Output, error: str | None
) -> None:
    """The last one ends the round."""
    repo.lock(session, round_.id)
    closed = repo.close_output(session, output.id, context.worker, "failed" if error else "done")
    if closed and error:
        repo.set_error(session, round_.id, error)
    _finish(context, session, round_.public_id)


def _finish(context: Context, session: Session, round_id: UUID) -> None:
    round_ = repo.get(session, round_id)
    states = {output.status for clip in round_.clips for output in clip.outputs}
    if round_.status == "rendering" and not states & {"queued", "running"}:
        round_.status = "ready" if states == {"done"} else "failed"
        # Only marked here: the grade is a task of its own, after the videos are published. Photos get none.
        if (
            round_.status == "ready"
            and round_.media == "video"
            and weights.grading(session, context.settings).status == "ready"
        ):
            round_.grade_status = "queued"
