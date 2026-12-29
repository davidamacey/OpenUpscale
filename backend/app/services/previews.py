"""A few seconds of a video with the settings of a job, beside a plain resize and the original.

A preview names its models. So it is refused for a part of a video that is in a blind round without scores, and
an earlier one of that part is hidden until the scores are saved: its pictures would give the round away.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas, schemas_photos
from app.config import Settings
from app.models import Preview, PreviewOutput
from app.repositories import jobs as jobs_repo
from app.repositories import previews as repo
from app.repositories import rounds
from app.services import (
    cards,
    engines,
    jobs,
    media,
    options,
    photo_areas,
    photo_estimates,
    photo_previews,
    presets,
    probe,
)
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Invalid, NotFound, Unavailable
from app.services.selection import Place
from app.services.wire import area, aware

LOG = logging.getLogger("openupscale.previews")
MAX_WAITING = 10
DEFAULT_START = 0.2
PLAIN = "plain-resize"
FINISHED = "Finished file"
# A few seconds say little about the size of the whole.
SIZE_RANGE = (0.7, 1.3)
# Other work on the card, and scenes that take longer to encode.
SLOWER = 1.3
BLIND = (
    "this part of the video is in a blind round that is not scored yet: choose another part, or save the "
    "scores first"
)


def folder_of(settings: Settings, preview_id: UUID) -> Path:
    return settings.work_dir / "previews" / str(preview_id)


def video_path(settings: Settings, preview_id: UUID, name: UUID | str = "original") -> Path:
    """The browser's MP4 of an output, or of the original."""
    return folder_of(settings, preview_id) / f"{name}.mp4"


def _is_judged(session: Session, settings: Settings, preview: Preview) -> bool:
    if preview.media == "photo":
        photo = (preview.root, preview.path)
        return photo_areas.is_judged(session, settings, photo, area(preview))
    judged = rounds.unscored_videos(session, preview.start_s, preview.start_s + preview.seconds)
    video = (preview.root, preview.path)
    return any(media.same_file(settings, video, other) for other in judged)


def _excerpt(
    settings: Settings, root: str, path: str, start_s: float | None, seconds: int
) -> Preview:
    source = media.resolve_video(settings, root, path)
    duration = probe.media_info(source).duration_s
    if start_s is None:
        start_s = round(max(0.0, min(DEFAULT_START * duration, duration - seconds)), 1)
    if start_s >= duration:
        raise Invalid(f"{path} ends before {start_s:g} s")
    # One spelling of each path, so that it can be compared with those of the rounds.
    return Preview(
        root=root,
        path=PurePosixPath(path).as_posix(),
        start_s=start_s,
        seconds=seconds,
        duration_s=duration,
    )


def _output(position: int, label: str, recipe: jobs.Recipe) -> PreviewOutput:
    fields = asdict(recipe)
    del fields["motion"]
    return PreviewOutput(position=position, label=label, **fields)


def _add(
    session: Session, settings: Settings, dispatcher: Dispatcher, preview: Preview
) -> schemas.Preview:
    if _is_judged(session, settings, preview):
        raise Conflict(BLIND)
    if len(repo.waiting_ids(session)) >= MAX_WAITING:
        raise Conflict(f"{MAX_WAITING} previews are waiting already: cancel one or wait")
    preview.status, preview.frame_rate = "queued", 0.0
    for output in preview.outputs:
        output.status = "queued"
    repo.add(session, preview)
    session.commit()
    try:
        dispatcher.previews()
    except Unavailable:
        LOG.warning("the worker could not be called; its next sweep finds the preview")
    return to_wire(session, settings, preview)


def _plain(session: Session, settings: Settings, like: jobs.Recipe, height: int) -> PreviewOutput:
    """The control: what the same file would be without a model or clean-up."""
    preset = presets.get(session, settings, PLAIN)
    fields = asdict(like) | {"preset": preset.name, "engine": preset.uses, "height": height}
    fields["cleanup"] = []
    return _output(0, preset.name, jobs.Recipe(**fields))


def create(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.PreviewRequest
) -> schemas.Preview:
    recipes = [
        jobs.recipe(session, settings, asked.preset_id, asked.overrides)
        for asked in request.settings
    ]
    cards.require_room(session, [recipe.engine for recipe in recipes])
    if len({recipe.motion for recipe in recipes}) > 1:
        raise Invalid("only settings with the same motion can be played in step")
    if any(recipe in recipes[:i] for i, recipe in enumerate(recipes)):
        raise Invalid("choose settings that differ")
    preview = _excerpt(settings, request.root, request.path, request.start_s, request.seconds)
    preview.motion = recipes[0].motion
    preview.outputs = [
        _plain(session, settings, recipes[0], max(recipe.height for recipe in recipes))
    ]
    for asked, recipe in zip(request.settings, recipes, strict=True):
        changed = asked.overrides.model_dump(exclude_none=True)
        label = f"{recipe.preset}, changed" if changed else recipe.preset
        taken = sum(output.label.startswith(label) for output in preview.outputs)
        position = len(preview.outputs)
        preview.outputs.append(
            _output(position, f"{label} ({taken + 1})" if taken else label, recipe)
        )
    return _add(session, settings, dispatcher, preview)


def of_job(
    session: Session,
    settings: Settings,
    dispatcher: Dispatcher,
    job_id: UUID,
    request: schemas.JobPreviewRequest,
) -> schemas.Preview:
    """The finished file itself, beside its source."""
    job = jobs_repo.get(session, job_id)
    if job is None:
        raise NotFound("no such job")
    if job.media == "photo":
        raise Invalid(
            "a finished photo needs no preview: it can be shown beside its source at once"
        )
    if job.status != "done" or not (settings.output_dir / job.target).is_file():
        raise Conflict("there is no finished file of this job")
    preview = _excerpt(settings, job.root, job.path, request.start_s, request.seconds)
    preview.motion = job.motion
    recipe = jobs.Recipe(
        job.preset or FINISHED,
        job.engine,
        job.height,
        job.motion,
        job.aspect,
        job.cleanup,
        job.output_settings,
    )
    made = _output(1, FINISHED, recipe)
    made.finished = job.target
    preview.outputs = [_plain(session, settings, recipe, job.height), made]
    return _add(session, settings, dispatcher, preview)


def _found(session: Session, preview_id: UUID, *, lock: bool = False) -> Preview:
    preview = repo.get(session, preview_id, lock=lock)
    if preview is None:
        raise NotFound("no such preview: they are kept for a week")
    return preview


def get(session: Session, settings: Settings, preview_id: UUID) -> schemas.Preview:
    return to_wire(session, settings, _found(session, preview_id))


def cancel(session: Session, settings: Settings, preview_id: UUID) -> schemas.Preview:
    preview = _found(session, preview_id, lock=True)
    if preview.status in repo.LIVE:
        preview.status = "cancelled"
        for output in preview.outputs:
            output.status = "cancelled"
    elif preview.status != "cancelled":
        raise Conflict(f"the preview is already {preview.status}")
    session.commit()
    return to_wire(session, settings, preview)


def _file(
    session: Session, settings: Settings, preview_id: UUID, output_id: UUID | None, path: Path
) -> Path:
    preview = _found(session, preview_id)
    done = {output.public_id for output in preview.outputs if output.status == "done"}
    shown = preview.status == "done" and (output_id is None or output_id in done)
    if not shown or not path.is_file() or _is_judged(session, settings, preview):
        raise NotFound("nothing to show")
    return path


def video_file(
    session: Session, settings: Settings, preview_id: UUID, output_id: UUID | None = None
) -> Path:
    """Of one output, or of the original."""
    path = video_path(settings, preview_id, output_id or "original")
    return _file(session, settings, preview_id, output_id, path)


def picture_file(
    session: Session, settings: Settings, preview_id: UUID, output_id: UUID | None = None
) -> Path:
    """The same of a photo."""
    folder = folder_of(settings, preview_id)
    path = photo_previews.picture_path(folder, output_id or "original")
    return _file(session, settings, preview_id, output_id, path)


def create_of_photo(
    session: Session, settings: Settings, request: schemas_photos.PhotoPreviewRequest
) -> schemas.Preview:
    return to_wire(session, settings, photo_previews.create(session, settings, request))


def queue(
    session: Session,
    settings: Settings,
    dispatcher: Dispatcher,
    preview_id: UUID,
    output_id: UUID,
    request: schemas.QueuePreview,
) -> schemas.QueuedBatch:
    """The whole video or photo, with exactly the settings that were looked at."""
    preview = _found(session, preview_id)
    output = next((o for o in preview.outputs if o.public_id == output_id), None)
    if output is None or output.finished:
        raise NotFound("no such settings in this preview")
    if preview.media == "photo":
        queued = photo_previews.queue(session, settings, preview, output, request)
        return schemas.QueuedBatch(**queued.model_dump(exclude={"refused", "refusals"}), hd=0)
    engines.require_installed(session, settings, [output.engine])
    options.require_encoder(session, schemas.OutputSettings(**output.output_settings))
    recipe = jobs.Recipe(
        output.preset,
        output.engine,
        output.height,
        preview.motion,
        output.aspect,
        output.cleanup,
        output.output_settings,
    )
    place = Place(preview.root, preview.path, request.on_existing == "keep_both")
    return jobs.queue_videos(session, settings, dispatcher, recipe, place)


def _waits_for(session: Session, preview: Preview) -> str | None:
    """What the cards are doing meanwhile. Of a round only that there is one."""
    if preview.status != "queued":
        return None
    if preview.media == "photo":
        return cards.photos_wait_for(session)
    if cards.any_idle(session):
        return None
    if running := jobs_repo.running_videos(session):
        known = [found.left_s for job in running if (found := jobs.progress(job))]
        # The first card that is free takes it.
        left = None if None in known else min(known, default=None)
        about = f", in about {max(1, round(left / 60))} min" if left is not None else ""
        return f"It starts after the video that is being upscaled{about}."
    if rounds.any_rendering(session, "video"):
        return "It starts after the blind round that is being rendered."
    held = cards.hold(session)
    return f"Nothing starts yet: {held}." if held else None


def _time(preview: Preview, output: PreviewOutput, share: float) -> schemas.Range | None:
    """For the whole video: at the speed that was measured, or, without one, from the time that this took."""
    if output.seconds_taken is None:
        return None
    if not output.fps:
        whole, once = output.seconds_taken * share, 0.0
    else:
        whole = preview.duration_s * preview.frame_rate / output.fps
        # Loading the model, and building its engine the first time.
        once = max(0.0, output.seconds_taken - whole / share)
    return schemas.Range(low=round(whole), high=round(whole * SLOWER + once))


def _size(output: PreviewOutput, share: float) -> schemas.Range | None:
    if output.size_bytes is None:
        return None
    low, high = (round(output.size_bytes * share * factor) for factor in SIZE_RANGE)
    return schemas.Range(low=low, high=high)


def _estimates(
    session: Session, preview: Preview
) -> Callable[[PreviewOutput], dict[str, schemas.Range | None]]:
    """Of the whole, for each output."""
    if preview.media == "photo":
        rates = photo_estimates.Rates(session)
        return lambda output: photo_previews.estimates(rates, preview, output)
    share = preview.duration_s / min(preview.seconds, preview.duration_s - preview.start_s)
    return lambda output: {
        "time_s": _time(preview, output, share),
        "size_bytes": _size(output, share),
    }


def _shown_at(preview: Preview, url: str, video: str, shown: bool) -> dict[str, str | None]:
    """Where the browser gets it, once it is there."""
    if preview.media == "photo":
        return {"video_url": None, "picture_url": f"{url}/picture" if shown else None}
    return {"video_url": f"{url}{video}" if shown else None}


def to_wire(session: Session, settings: Settings, preview: Preview) -> schemas.Preview:
    hidden = _is_judged(session, settings, preview)
    done = preview.status == "done" and not hidden
    url = f"/api/previews/{preview.public_id}"
    estimates = _estimates(session, preview)
    original = _shown_at(preview, f"{url}/original", "", done)
    return schemas.Preview(
        id=preview.public_id,
        media=preview.media,
        source=f"{preview.root}/{preview.path}",
        start_s=preview.start_s,
        seconds=preview.seconds,
        motion=preview.motion,
        area=area(preview),
        status=preview.status,
        frame_rate=preview.frame_rate,
        waits_for=_waits_for(session, preview),
        note=preview.note,
        hidden=hidden,
        created_at=aware(preview.created_at),
        original=schemas.Original(
            status="done" if preview.status == "done" else "queued",
            video_url=original["video_url"],
        ),
        original_picture_url=original.get("picture_url"),
        outputs=[
            schemas.PreviewOutput(
                id=output.public_id,
                label=output.label,
                status=output.status,
                **_shown_at(
                    preview,
                    f"{url}/outputs/{output.public_id}",
                    "/video",
                    done and output.status == "done",
                ),
                note=output.note,
                engine=output.engine,
                height=output.height,
                aspect=output.aspect,
                cleanup=output.cleanup,
                output_settings=output.output_settings,
                scale=output.scale,
                photo_settings=output.photo_settings,
                **estimates(output),
                can_queue=output.finished is None and output.status == "done",
            )
            for output in preview.outputs
        ],
    )
