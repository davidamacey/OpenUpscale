"""Make previews: what openupscale.sh makes of a few seconds, as videos for the browser (excerpts.py)."""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from app import schemas
from app.models import Preview, PreviewOutput, utcnow
from app.repositories import previews as repo
from app.services import cards
from app.services.errors import ServiceError
from app.services.previews import folder_of, video_path
from app.worker import excerpts, process, progress
from app.worker.context import Context
from app.worker.lease import Lease, closed_on_error, stored, tried

LOG = logging.getLogger("openupscale.previews")
UNREADABLE = "the video could not be read"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"


def run_waiting(context: Context) -> None:
    """Those there is room for on this card."""
    without = stored(context, lambda s: cards.too_large(s, context.card))
    for preview_id in stored(context, lambda s: repo.waiting_ids(s, without)):
        make(context, preview_id)


def make(context: Context, preview_id: UUID) -> None:
    if not stored(context, lambda s: repo.claim(s, preview_id, context.worker, utcnow())):
        return
    preview = stored(context, lambda s: repo.get(s, preview_id))
    lease = Lease(context, lambda s, now: repo.renew(s, preview.id, context.worker, now))
    context = replace(context, should_stop=lease.lost)
    folder = folder_of(context.settings, preview_id)
    kept = False

    def close(status: str, note: str | None = None) -> bool:
        return stored(context, lambda s: repo.close(s, preview.id, context.worker, status, note))

    try:
        with closed_on_error(lambda: close("failed", UNEXPECTED)):
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            try:
                note = _make(context, preview, folder)
                kept = close("failed" if note else "done", note) and note is None
            except process.Stopped:
                LOG.info("preview %s was cancelled", preview_id)
            except excerpts.RenderError as error:
                LOG.exception("preview %s", preview_id)
                close("failed", error.reason)
            except (ServiceError, OSError, KeyError, StopIteration, ValueError):
                LOG.exception("preview %s", preview_id)
                close("failed", UNREADABLE)
    finally:
        # Whoever took it over works in the same folder.
        own = tried(context, lambda s: repo.is_with(s, preview.id, context.worker), otherwise=False)
        left = folder.glob("*") if kept else [folder]
        for path in left if own else ():
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)


def _make(context: Context, preview: Preview, folder: Path) -> str | None:
    """Why there is nothing to compare, or None."""
    excerpt = excerpts.cut_excerpt(context, preview, preview.motion, folder)
    stored(context, lambda s: repo.set_frame_rate(s, preview.id, float(excerpt.rate)))
    excerpts.make_original(context, excerpt, video_path(context.settings, preview.public_id))
    failed = {}
    for output in preview.outputs:
        if context.should_stop():
            raise process.Stopped("between two versions")
        _note(context, output, status="running", note=None)
        try:
            measured = _version(context, preview, output, excerpt, folder)
        except excerpts.RenderError as error:
            LOG.exception("output %s of preview %s", output.position, preview.public_id)
            failed[output.position] = error.reason
            _note(context, output, status="failed", note=error.reason)
        else:
            _note(context, output, status="done", **measured)
    # The plain resize alone is nothing to compare.
    others = len(preview.outputs) - 1
    if 0 in failed or len(failed) == others:
        return next(iter(failed.values()))
    return None


def _note(context: Context, output: PreviewOutput, **values: str | float | None) -> None:
    stored(context, lambda s: repo.set_output(s, output.id, context.worker, **values))


def _version(
    context: Context,
    preview: Preview,
    output: PreviewOutput,
    excerpt: excerpts.Excerpt,
    folder: Path,
) -> dict[str, float | None]:
    """Its video for the browser, and what it took."""
    own = folder / str(output.public_id)
    target = video_path(context.settings, preview.public_id, output.public_id)
    if output.finished:
        part = _cut_finished(context, preview, context.settings.output_dir / output.finished, own)
        excerpts.review_copy(context, excerpt, part, target)
        return {}
    began = time.monotonic()
    # The excerpt's sound is lossless and would count for more than the pictures.
    written = schemas.OutputSettings(**output.output_settings | {"audio": "aac"})
    made = excerpts.render_engine(
        context, excerpt, output.engine, output.height, own, written, output.aspect, output.cleanup
    )
    taken = time.monotonic() - began
    excerpts.review_copy(context, excerpt, made.file, target)
    return {
        "size_bytes": made.file.stat().st_size,
        "seconds_taken": taken,
        "fps": progress.measured_fps(made.log),
    }


def _cut_finished(context: Context, preview: Preview, file: Path, folder: Path) -> Path:
    """The same seconds of the finished file."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "finished.mkv"
    excerpts.must(
        context,
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(preview.start_s), "-i", str(file),
            "-t", str(preview.seconds), "-map", "0:v:0", "-c:v", "ffv1", str(target),
        ],
        "cutting the finished file",
    )  # fmt: skip
    return target
