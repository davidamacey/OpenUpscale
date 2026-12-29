"""Upscale jobs."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import timedelta
from itertools import batched, count
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Batch, Job, utcnow
from app.repositories import batches as batches_repo
from app.repositories import jobs as repo
from app.services import batches, cards, engines, media, options, presets, queue, selection
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, NotFound
from app.services.selection import Place
from app.services.wire import aware

# Longer than the worker needs to end a cancelled job, and than two of its heartbeats.
STOPPING = timedelta(minutes=2)
# Before that the speed still includes the start of the model.
SETTLED = timedelta(seconds=30)
# What a file system holds in one name, in bytes.
MAX_NAME_BYTES = 255


@dataclass(frozen=True)
class Recipe:
    """What a job does, worked out when it is queued: a later change of the preset does not reach it."""

    preset: str
    engine: str
    height: int
    motion: str
    aspect: str
    cleanup: list[str]
    output_settings: dict


def recipe(session: Session, settings: Settings, preset_id: str, own: schemas.Overrides) -> Recipe:
    preset = presets.get(session, settings, preset_id)
    written = own.output_settings or preset.output_settings
    engine = own.engine or preset.uses
    engines.require_installed(session, settings, [engine])
    options.require_encoder(session, written)
    return Recipe(
        preset=preset.name,
        engine=engine,
        height=own.height or preset.height,
        motion=own.motion or preset.motion,
        aspect=own.aspect or preset.aspect,
        cleanup=preset.cleanup if own.cleanup is None else own.cleanup,
        output_settings=written.model_dump(),
    )


def _fits(target: str, container: str) -> bool:
    """With room for the number of a second file of the same video."""
    name = f"{PurePosixPath(target).name} (99).{container}"
    return len(name.encode()) <= MAX_NAME_BYTES


def _targets(settings: Settings, root: str, recipe: Recipe, found: list[str]) -> dict[str, str]:
    """Source path to the output file it will become, relative to the output folder and without its
    extension.

    The engine and a chosen motion, shape or clean-up are in the name, so the result of another choice is never taken for
    this one. Videos that differ only in extension keep it in the name, so they do not overwrite each other.
    """
    base = media.root_dir(settings, root)
    shared: Counter[str] = Counter()
    for folder in {PurePosixPath(path).parent for path in found}:
        shared.update(
            str(folder / PurePosixPath(sibling.name).stem)
            for sibling in (base / folder).iterdir()
            if media.VIDEO_RE.search(sibling.name)
        )
    result = {}
    for path in found:
        source = PurePosixPath(path)
        stem = source.stem if shared[str(source.parent / source.stem)] < 2 else source.name
        motion = "" if recipe.motion == "auto" else f".{recipe.motion}"
        aspect = "" if recipe.aspect == "source" else f".{recipe.aspect.replace(':', 'x')}"
        cleanup = f".{'-'.join(recipe.cleanup)}" if recipe.cleanup else ""
        name = f"{stem}.{recipe.height}p.{recipe.engine}{motion}{aspect}{cleanup}"
        result[path] = str(PurePosixPath(root, source.parent, name))
    return result


def _live(session: Session, targets: list[str]) -> dict[str, Job]:
    found = {}
    for some in batched(targets, selection.LOOKED_UP_AT_ONCE):
        found |= repo.live_by_targets(session, list(some))
    return found


def _placed(
    session: Session,
    settings: Settings,
    recipe: Recipe,
    targets: dict[str, str],
    keep_both: bool,
) -> Iterator[tuple[str, str, Job | None]]:
    """(source, output file, the job that is making it already). A video whose finished file is there is left
    out, or with keep_both gets the first name that is free."""
    container = recipe.output_settings["container"]
    for number in count(1):
        ending = f"{f' ({number})' if number > 1 else ''}.{container}"
        live = _live(session, [f"{name}{ending}" for name in targets.values()])
        again = {}
        for path, name in targets.items():
            target = f"{name}{ending}"
            job = live.get(target)
            if keep_both and job and job.output_settings != recipe.output_settings:
                again[path] = name
            elif job or not (settings.output_dir / target).exists():
                yield path, target, job
            elif keep_both:
                again[path] = name
        if not again:
            return
        targets = again


def _asked(
    session: Session, settings: Settings, request: schemas.JobRequest
) -> tuple[Recipe, Place]:
    wanted = recipe(session, settings, request.preset_id, request.overrides)
    if request.card is not None:
        cards.require(session, request.card)
    cards.require_room(session, [wanted.engine], request.card)
    return wanted, Place(
        root=request.root,
        path=request.path,
        keep_both=request.on_existing == "keep_both",
        card=request.card,
        scope=request.scope,
        needed_only=request.needed_only,
    )


def create(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.JobRequest
) -> schemas.QueuedBatch:
    return queue_videos(session, settings, dispatcher, *_asked(session, settings, request))


def plan(session: Session, settings: Settings, request: schemas.JobRequest) -> schemas.QueuePlan:
    """What create would do now."""
    new, counts = _sorted_out(session, settings, *_asked(session, settings, request))
    return schemas.QueuePlan(new=len(new), **counts)


def _sorted_out(
    session: Session, settings: Settings, recipe: Recipe, place: Place
) -> tuple[list[tuple[str, str]], dict]:
    """(source, output file) of each job to make, and what else there is to say of the videos asked for."""
    found = selection.select(session, settings, place)
    named = _targets(settings, place.root, recipe, found.paths)
    container = recipe.output_settings["container"]
    targets = {path: name for path, name in named.items() if _fits(name, container)}
    placed = list(_placed(session, settings, recipe, targets, place.keep_both))
    new = [(path, target) for path, target, live in placed if live is None]
    return new, {
        "label": found.label,
        "already": found.already + len(placed) - len(new),
        "finished": found.finished + len(targets) - len(placed),
        "hd": found.hd,
        "unmeasured": found.unmeasured,
        "skipped": found.skipped,
        "too_long": len(named) - len(targets),
    }


def queue_videos(
    session: Session, settings: Settings, dispatcher: Dispatcher, recipe: Recipe, place: Place
) -> schemas.QueuedBatch:
    """One job per video. A video already queued or running is counted, not queued twice."""
    new, counts = _sorted_out(session, settings, recipe, place)
    batch = Batch(label=counts["label"]) if new else None
    if batch:
        batches_repo.add(session, batch)
    for path, target in new:
        job = Job(
            root=place.root,
            path=path,
            batch=batch,
            **asdict(recipe),
            status="queued",
            card=place.card,
            target=target,
            log="",
        )
        repo.add(session, job)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("the same file was queued at the same moment, try again") from error
    queue.wake(session, dispatcher)
    return schemas.QueuedBatch(
        batch=batches.to_wire(session, [batch])[0] if batch else None,
        **{name: counts[name] for name in ("already", "finished", "hd", "skipped", "too_long")},
    )


def get(session: Session, job_id: UUID) -> schemas.Job:
    job = repo.get(session, job_id)
    if job is None:
        raise NotFound("no such job")
    return to_wire(session, job)


def page(session: Session, asked: schemas.JobQuery) -> schemas.Page[schemas.JobSummary]:
    limit = asked.limit
    rows = repo.page(
        session, asked.cursor, limit + 1, asked.q, asked.status, asked.view, asked.media
    )
    known = cards.listing(session)
    items = [schemas.JobSummary(**_fields(job, known)) for job in rows[:limit]]
    return schemas.Page[schemas.JobSummary](
        items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None
    )


def _locked(session: Session, job_id: UUID) -> Job:
    job = repo.get(session, job_id, lock=True)
    if job is None:
        raise NotFound("no such job")
    return job


def cancel(session: Session, job_id: UUID) -> schemas.Job:
    """The row lock is the one the worker takes to publish, so a cancel wins or comes too late."""
    job = _locked(session, job_id)
    if job.status in repo.LIVE:
        job.status, job.finished_at = "cancelled", utcnow()
    elif job.status != "cancelled":
        raise Conflict(f"the job is already {job.status}")
    session.commit()
    return to_wire(session, job)


def retry(session: Session, dispatcher: Dispatcher, job_id: UUID) -> schemas.Job:
    """The same job again, with the settings it had. It goes back to its old place in the queue."""
    job = _locked(session, job_id)
    if job.status not in ("failed", "cancelled"):
        raise Conflict(
            f"only a failed or cancelled job can be tried again: this one is {job.status}"
        )
    # The worker clears it when it has let go of a cancelled job; one that died never does.
    if job.heartbeat_at and utcnow() - aware(job.heartbeat_at) < STOPPING:
        raise Conflict("the job is still being stopped, try again in a moment")
    job.status, job.log, job.note, job.heartbeat_at = "queued", "", None, None
    job.position, job.interrupted = 0, 0
    for name, value in repo.NOT_STARTED.items():
        setattr(job, name, value)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("another job is making the same file already") from error
    queue.wake(session, dispatcher)
    return to_wire(session, job)


def move_to_top(session: Session, job_id: UUID) -> schemas.Job:
    job = _locked(session, job_id)
    if job.status != "queued":
        raise Conflict(f"only a waiting job can be moved: this one is {job.status}")
    job.position = repo.first_position(session) - 1
    session.commit()
    return to_wire(session, job)


def progress(job: Job) -> schemas.JobProgress | None:
    if job.status != "running":
        return None
    left = None
    settled = job.started_at and utcnow() - aware(job.started_at) >= SETTLED
    if settled and job.stage == "upscaling" and job.frames_total and job.fps:
        left = round(max(0, job.frames_total - (job.frames_done or 0)) / job.fps)
    return schemas.JobProgress(
        stage=job.stage or "preparing",
        frames_done=job.frames_done,
        frames_total=job.frames_total,
        fps=job.fps,
        left_s=left,
    )


def _fields(job: Job, known: list[schemas.Gpu]) -> dict:
    waits_for = None
    if job.status == "queued":
        waits_for = cards.waits_for(job.card, known) if job.card is not None else None
        mine = [card for card in known if job.card in (None, card.index)]
        waits_for = waits_for or cards.waits_for_room(job.engine, mine)
    return {
        "id": job.public_id,
        "media": job.media,
        "source": f"{job.root}/{job.path}",
        "batch": schemas.BatchName(id=job.batch.public_id, label=job.batch.label)
        if job.batch
        else None,
        "preset": job.preset,
        "engine": job.engine,
        "height": job.height,
        "motion": job.motion,
        "aspect": job.aspect,
        "cleanup": job.cleanup,
        "status": job.status,
        "output_settings": job.output_settings if job.media == "video" else None,
        "scale": job.scale,
        "photo_settings": job.photo_settings,
        "pixels": job.pixels,
        "progress": progress(job),
        "output": job.target if job.status == "done" else None,
        "output_bytes": job.output_bytes,
        "note": job.note,
        "card": job.card,
        "runs_on": cards.card_of(job.worker) if job.status == "running" else None,
        "waits_for": waits_for,
        "created_at": aware(job.created_at),
        "started_at": aware(job.started_at) if job.started_at else None,
        "finished_at": aware(job.finished_at) if job.finished_at else None,
    }


def to_wire(session: Session, job: Job) -> schemas.Job:
    return schemas.Job(**_fields(job, cards.listing(session)), log=job.log)
