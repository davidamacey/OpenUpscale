"""The original excerpt of a round rendered before originals were kept, or whose original failed.

Cut again from the read-only source. In a work folder of its own: the cleanup deletes the ones of the rounds.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from uuid import UUID

from app.models import Clip, Round
from app.repositories import rounds as repo
from app.services.errors import ServiceError
from app.worker import excerpts, render
from app.worker.context import Context
from app.worker.lease import alone_in, closed_on_error, stored

LOG = logging.getLogger("openupscale.originals")


def make_originals(context: Context, round_id: UUID) -> None:
    round_ = stored(context, lambda s: repo.get(s, round_id))
    if round_ is None or round_.status not in repo.JUDGED:
        return
    for clip in round_.clips:
        if clip.original_status == "queued":
            folder = context.settings.work_dir / "originals" / str(clip.public_id)
            folder.mkdir(parents=True, exist_ok=True)
            # Another worker may have been sent the same.
            with alone_in(folder) as alone:
                if alone and stored(context, lambda s, c=clip: repo.waits_for_original(s, c.id)):
                    _make(context, round_, clip, folder)


def _make(context: Context, round_: Round, clip: Clip, folder: Path) -> None:
    def failed() -> None:
        stored(context, lambda s: repo.set_original(s, clip.id, "failed"))

    try:
        with closed_on_error(failed):
            try:
                excerpt = excerpts.cut_excerpt(context, clip, round_.motion, folder)
            except (
                excerpts.RenderError,
                ServiceError,
                OSError,
                KeyError,
                StopIteration,
                ValueError,
            ):
                LOG.exception("cannot cut clip %s again", clip.public_id)
                failed()
            else:
                render.keep_original(context, round_, clip, excerpt)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
