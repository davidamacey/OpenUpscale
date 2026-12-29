"""What a card does of photos: the photos of the queue, previews and versions of blind rounds.

Each is taken from the database here, as one or more pieces for the program that enlarges photos, and what became of a
piece is stored here. The lane (photos.py) keeps them apart from the program.
"""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.models import Clip, Job, Output, Preview, PreviewOutput, Round, Shared, utcnow
from app.repositories import jobs as jobs_repo
from app.repositories import photos as repo
from app.repositories import previews as previews_repo
from app.repositories import rounds as rounds_repo
from app.services import media, photo_files, photo_previews, photo_rounds
from app.services.errors import ServiceError
from app.services.previews import folder_of
from app.worker import excerpts, render
from app.worker.context import Context
from app.worker.lease import closed_on_error, stored
from app.worker.publish import SKIPPED, close

LOG = logging.getLogger("openupscale.photos")
BROKEN = "the program that enlarges photos ended: the reason is in the worker's log"
UNEXPECTED = "stopped by an unexpected error, the reason is in the worker's log"
# Shown before a round is scored, so it never says which version it was.
UNREADABLE = "a source photo could not be read"


def _nothing() -> None:
    """Most pieces need no word that they have begun."""


@dataclass
class Piece:
    """One line for the program. The row is what is leased: a preview has several pieces."""

    table: type[Shared]
    row: UUID
    ask: dict
    # With the answer of the program, and with its reason.
    done: Callable[[dict], None]
    failed: Callable[[str], None]
    # The program ended without having touched it.
    dropped: Callable[[], None]
    began: Callable[[], None] = _nothing


def claim(context: Context, limit: int, with_jobs: bool) -> list[Piece]:
    """The next pieces: of a preview, since somebody waits for it, then of rounds, then of the queue."""
    now, worker = utcnow(), context.worker
    if ids := stored(context, lambda s: repo.claim_previews(s, worker, now, 1)):
        [preview] = stored(context, lambda s: repo.previews(s, ids))
        return _Preview(context, preview).pieces()
    if ids := stored(context, lambda s: repo.claim_outputs(s, worker, now, limit)):
        places = stored(context, lambda s: repo.outputs(s, ids))
        return [piece for place in places for piece in _of_round(context, *place)]
    if with_jobs and (
        ids := stored(context, lambda s: repo.claim_jobs(s, worker, context.card, now, limit))
    ):
        jobs = stored(context, lambda s: repo.jobs(s, ids))
        return [piece for job in jobs for piece in _of_job(context, job)]
    return []


def _log(answer: dict) -> str:
    return ", ".join(f"{name} {seconds:.1f} s" for name, seconds in answer["stages"].items())


def _of_job(context: Context, job: Job) -> list[Piece]:
    settings = context.settings

    def failed(why: str) -> None:
        close(context, job, "failed", why, note=why)

    def done(answer: dict) -> None:
        made = Path(answer["target"])
        # What it became gives a file its extension, which is not always known before.
        target = str(PurePosixPath(job.target).with_suffix(made.suffix))
        final = settings.output_dir / target
        try:
            final.parent.mkdir(parents=True, exist_ok=True)
            found = {"target": target, "pixels": answer["pixels"]}
            close(context, job, "done", _log(answer), made, final, answer["note"] or None, **found)
        except OSError as error:
            failed(str(error))

    with closed_on_error(lambda: failed(UNEXPECTED)):
        if (settings.output_dir / job.target).exists():
            close(context, job, "done", "", note=SKIPPED)
            return []
        try:
            source = media.resolve_photo(settings, job.root, job.path)
        except (ServiceError, OSError) as error:
            failed(str(error))
            return []
    ask = {"source": str(source), "engine": job.engine, "scale": job.scale, **job.photo_settings}
    return [
        Piece(
            Job,
            job.public_id,
            ask,
            done,
            failed,
            dropped=lambda: stored(
                context, lambda s: jobs_repo.interrupt(s, job.public_id, context.worker)
            ),
            began=lambda: stored(
                context,
                lambda s: jobs_repo.set_progress(
                    s, job.public_id, context.worker, stage="upscaling", started_at=utcnow()
                ),
            ),
        )
    ]


def _area(row: Clip | Preview) -> dict[str, int]:
    return {"x": row.area_x, "y": row.area_y, "w": row.area_w, "h": row.area_h}


def _draw_original(context: Context, row: Clip | Preview, target: Path) -> Path:
    """Its area as the browser shows it. Gives the photo."""
    source = media.resolve_photo(context.settings, row.root, row.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    photo_files.draw(context.settings, source, target, area=tuple(_area(row).values()))
    return source


class _Preview:
    def __init__(self, context: Context, preview: Preview) -> None:
        self._context, self._preview = context, preview
        self._folder = folder_of(context.settings, preview.public_id)
        self._left = len(preview.outputs)
        self._failed: dict[int, str] = {}

    def _close(self, status: str, note: str | None = None) -> None:
        key, worker = self._preview.id, self._context.worker
        stored(self._context, lambda s: previews_repo.close(s, key, worker, status, note))

    def pieces(self) -> list[Piece]:
        with closed_on_error(lambda: self._close("failed", UNEXPECTED)):
            shutil.rmtree(self._folder, ignore_errors=True)
            try:
                picture = photo_previews.picture_path(self._folder)
                source = _draw_original(self._context, self._preview, picture)
            except (ServiceError, OSError) as error:
                LOG.exception("preview %s", self._preview.public_id)
                self._close("failed", str(error))
                return []
        return [self._piece(output, source) for output in self._preview.outputs]

    def _piece(self, output: PreviewOutput, source: Path) -> Piece:
        ask = {
            "source": str(source),
            "engine": output.engine,
            "scale": output.scale,
            "area": _area(self._preview),
            **output.photo_settings,
        }

        def note(**values: str | float | None) -> None:
            worker = self._context.worker
            stored(
                self._context, lambda s: previews_repo.set_output(s, output.id, worker, **values)
            )

        def done(answer: dict) -> None:
            picture = photo_previews.picture_path(self._folder, output.public_id)
            try:
                photo_files.draw(self._context.settings, Path(answer["target"]), picture)
            except (ServiceError, OSError) as error:
                failed(str(error))
                return
            note(status="done", seconds_taken=answer["seconds"])
            self._ended()

        def failed(why: str) -> None:
            self._failed[output.position] = why
            note(status="failed", note=why)
            self._ended()

        return Piece(
            Preview,
            self._preview.public_id,
            ask,
            done,
            failed,
            dropped=lambda: failed(BROKEN),
            began=lambda: note(status="running", note=None),
        )

    def _ended(self) -> None:
        self._left -= 1
        if self._left:
            return
        # The plain resize alone is nothing to compare.
        others = len(self._preview.outputs) - 1
        if 0 in self._failed or len(self._failed) == others:
            self._close("failed", next(iter(self._failed.values())))
        else:
            self._close("done")


def _of_round(context: Context, round_: Round, clip: Clip, output: Output) -> list[Piece]:
    settings = context.settings

    def end(error: str | None) -> None:
        stored(context, lambda s: render.end_output(context, s, round_, output, error))

    def failed(why: str) -> None:
        LOG.warning("output %s failed: %s", output.public_id, why)
        end(excerpts.NOT_MADE)

    def done(answer: dict) -> None:
        picture = photo_rounds.picture_path(settings, round_.public_id, output.public_id)
        try:
            picture.parent.mkdir(parents=True, exist_ok=True)
            photo_files.draw(settings, Path(answer["target"]), picture)
            # The time of the file would tell how long its model took.
            os.utime(picture, (0, 0))
        except (ServiceError, OSError) as error:
            failed(str(error))
            return
        end(None)

    with closed_on_error(lambda: end(UNEXPECTED)):
        try:
            source = media.resolve_photo(settings, clip.root, clip.path)
        except (ServiceError, OSError):
            LOG.exception("clip %s", clip.public_id)
            end(UNREADABLE)
            return []
    ask = {
        "source": str(source),
        "engine": output.engine,
        "scale": round_.scale,
        "area": _area(clip),
        # Without a loss of its own.
        "format": "png",
    }
    return [Piece(Output, output.public_id, ask, done, failed, dropped=lambda: failed(BROKEN))]


def draw_waiting_original(context: Context) -> bool:
    """Of a clip of a round. It needs no card. False when none waits."""
    found = stored(context, repo.waiting_original)
    if found is None:
        return False
    round_id, clip = found

    def end(status: str) -> None:
        stored(context, lambda s: rounds_repo.set_original(s, clip.id, status))

    with closed_on_error(lambda: end("failed")):
        try:
            picture = photo_rounds.picture_path(context.settings, round_id, clip.public_id)
            _draw_original(context, clip, picture)
        except (ServiceError, OSError):
            # The round can be judged without it.
            LOG.exception("no original of clip %s", clip.public_id)
            end("failed")
        else:
            end("done")
    return True
