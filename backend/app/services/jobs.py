"""Upscale jobs."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import batched, count
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Job
from app.repositories import jobs as repo
from app.repositories import state
from app.services import engines, media, options
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Invalid, NotFound, Unavailable
from app.services.wire import aware

LOOKED_UP_AT_ONCE = 500


def _engine(session: Session, settings: Settings, request: schemas.JobRequest) -> str:
    engine = request.engine or state.profile_engine(session, request.source_kind)
    if engine is None:
        raise Invalid(f"no model is chosen for {request.source_kind} yet: name one")
    engines.require_installed(settings, [engine])
    return engine


def _targets(
    settings: Settings, request: schemas.JobRequest, engine: str, found: list[str]
) -> dict[str, str]:
    """Source path to the output file it will become, relative to the output folder and without its
    extension.

    The engine and a chosen motion are in the name, so the result of another choice is never taken for
    this one. Videos that differ only in extension keep it in the name, so they do not overwrite each other.
    """
    base = media.root_dir(settings, request.root)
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
        motion = "" if request.motion == "auto" else f".{request.motion}"
        name = f"{stem}.{request.height}p.{engine}{motion}"
        result[path] = str(PurePosixPath(request.root, source.parent, name))
    return result


def _live(session: Session, targets: list[str]) -> dict[str, Job]:
    found = {}
    for some in batched(targets, LOOKED_UP_AT_ONCE):
        found |= repo.live_by_targets(session, list(some))
    return found


def _placed(
    session: Session, settings: Settings, request: schemas.JobRequest, targets: dict[str, str]
) -> Iterator[tuple[str, str, Job | None]]:
    """(source, output file, the job that is making it already). A video whose finished file is there is left
    out, or with keep_both gets the first name that is free."""
    chosen = request.output_settings.model_dump()
    keep_both = request.on_existing == "keep_both"
    for number in count(1):
        ending = f"{f' ({number})' if number > 1 else ''}.{request.output_settings.container}"
        live = _live(session, [f"{name}{ending}" for name in targets.values()])
        again = {}
        for path, name in targets.items():
            target = f"{name}{ending}"
            job = live.get(target)
            if keep_both and job and job.output_settings != chosen:
                again[path] = name
            elif job or not (settings.output_dir / target).exists():
                yield path, target, job
            elif keep_both:
                again[path] = name
        if not again:
            return
        targets = again


def create(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.JobRequest
) -> schemas.QueuedJobs:
    """One job per video. A video already queued or running is returned, not queued twice."""
    engine = _engine(session, settings, request)
    options.require_encoder(session, request.output_settings)
    found, skipped = media.videos_in(settings, request.root, request.path)
    targets = _targets(settings, request, engine, found)
    listed, new = [], []
    for path, target, live in _placed(session, settings, request, targets):
        job = live
        if job is None:
            job = Job(
                root=request.root,
                path=path,
                engine=engine,
                height=request.height,
                motion=request.motion,
                output_settings=request.output_settings.model_dump(),
                status="queued",
                target=target,
                log="",
            )
            repo.add(session, job)
            new.append(job)
        listed.append(job)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("the same file was queued at the same moment, try again") from error
    for index, job in enumerate(new):
        try:
            dispatcher.upscale_job(job.public_id)
        except Unavailable:
            for unsent in new[index:]:
                unsent.status, unsent.log = "failed", "the job queue was not reachable"
            session.commit()
            raise
    return schemas.QueuedJobs(
        jobs=[to_wire(job) for job in listed],
        finished=len(found) - len(listed),
        skipped=skipped,
    )


def get(session: Session, job_id: UUID) -> schemas.Job:
    job = repo.get(session, job_id)
    if job is None:
        raise NotFound("no such job")
    return to_wire(job)


def page(session: Session, asked: schemas.JobQuery) -> schemas.Page[schemas.Job]:
    limit = asked.limit
    rows = repo.page(session, asked.cursor, limit + 1, asked.q, asked.status)
    items = [to_wire(job) for job in rows[:limit]]
    return schemas.Page[schemas.Job](
        items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None
    )


def cancel(session: Session, job_id: UUID) -> schemas.Job:
    """The row lock is the one the worker takes to publish, so a cancel wins or comes too late."""
    job = repo.get(session, job_id, lock=True)
    if job is None:
        raise NotFound("no such job")
    if job.status in repo.LIVE:
        job.status = "cancelled"
    elif job.status != "cancelled":
        raise Conflict(f"the job is already {job.status}")
    session.commit()
    return to_wire(job)


def to_wire(job: Job) -> schemas.Job:
    return schemas.Job(
        id=job.public_id,
        source=f"{job.root}/{job.path}",
        engine=job.engine,
        height=job.height,
        motion=job.motion,
        status=job.status,
        output_settings=job.output_settings,
        note=job.note,
        output=job.target if job.status == "done" else None,
        log=job.log,
        created_at=aware(job.created_at),
    )
