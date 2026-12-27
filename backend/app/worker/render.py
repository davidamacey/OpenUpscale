"""Render a blind round: the excerpts of its clips, and every engine's version of each (excerpts.py)."""

from __future__ import annotations

import logging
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
from app.worker.lease import Lease, closed_on_error, stored

LOG = logging.getLogger("openupscale.render")
# Shown in the browser before the round is scored: it says what happened, never to which version.
UNREADABLE = "a source clip could not be read"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"


def render_round(context: Context, round_id: UUID) -> None:
    if not stored(context, lambda s: repo.claim(s, round_id, utcnow())):
        return
    round_ = stored(context, lambda s: repo.get(s, round_id))
    lease = Lease(context, lambda s, now: repo.renew(s, round_.id, now))
    context = replace(context, should_stop=lease.lost)
    with closed_on_error(lambda: stored(context, lambda s: repo.fail(s, round_.id, UNEXPECTED))):
        try:
            for clip in round_.clips:
                _render_clip(context, round_, clip)
        except process.Stopped:
            LOG.info("round %s was cancelled", round_id)
            return
        stored(context, lambda s: _finish(context, s, round_id))


def _render_clip(context: Context, round_: Round, clip: Clip) -> None:
    folder = context.settings.work_dir / "rounds" / str(round_.public_id) / str(clip.public_id)
    pending = [output for output in clip.outputs if output.status in ("queued", "running")]
    if not pending:
        return
    excerpt = error = None
    try:
        # Not emptied: after a restart it still holds the masters of the outputs already done.
        folder.mkdir(parents=True, exist_ok=True)
        excerpt = excerpts.cut_excerpt(context, clip, round_.motion, folder)
    except (excerpts.RenderError, ServiceError, OSError, KeyError, StopIteration, ValueError):
        LOG.exception("cannot cut clip %s", clip.public_id)
        error = UNREADABLE
    else:
        stored(context, lambda s: repo.set_frame_rate(s, clip.id, float(excerpt.rate)))
        if clip.original_status == "queued":
            keep_original(context, round_, clip, excerpt)
    for output in pending:
        if context.should_stop():
            raise process.Stopped("between two versions")
        if not stored(context, lambda s, key=output.id: repo.claim_output(s, key)):
            continue
        found = error or _render_output(context, round_, excerpt, output, folder)
        stored(context, lambda s, key=output.id, why=found: _close_output(s, round_.id, key, why))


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


def _render_output(
    context: Context, round_: Round, excerpt: excerpts.Excerpt, output: Output, folder: Path
) -> str | None:
    """Why it failed, or None."""
    try:
        made = excerpts.render_engine(
            context, excerpt, output.engine, round_.height, folder / str(output.public_id)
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


def _close_output(session: Session, round_key: int, output_key: int, error: str | None) -> None:
    repo.close_output(session, output_key, "failed" if error else "done")
    if error:
        repo.set_error(session, round_key, error)


def _finish(context: Context, session: Session, round_id: UUID) -> None:
    round_ = repo.get(session, round_id, lock=True)
    states = {output.status for clip in round_.clips for output in clip.outputs}
    if round_.status == "rendering" and not states & {"queued", "running"}:
        round_.status = "ready" if states == {"done"} else "failed"
        round_.heartbeat_at = None
        # Only marked here: the grade is a task of its own, after the videos are published.
        if (
            round_.status == "ready"
            and weights.grading(session, context.settings).status == "ready"
        ):
            round_.grade_status = "queued"
