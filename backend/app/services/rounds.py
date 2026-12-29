"""Blind rounds. Nothing that says which engine made an output, or how the machine graded it, leaves here
before the scores."""

from __future__ import annotations

import random
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Clip, Output, OutputGrade, Round
from app.repositories import grades as grades_repo
from app.repositories import rounds as repo
from app.services import cards, engines, grading, media, probe
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Invalid, NotFound, Unavailable
from app.services.wire import area, aware

_SHUFFLE = random.SystemRandom()
LABELS = "ABCDEF"


def folder_of(settings: Settings, round_id: UUID) -> Path:
    return settings.work_dir / "rounds" / str(round_id)


def shuffled(engines: list[str]) -> list[tuple[str, str]]:
    """(label, engine), in an order that nobody knows."""
    return list(zip(LABELS, _SHUFFLE.sample(engines, len(engines)), strict=False))


def review_path(settings: Settings, round_id: UUID, output_id: UUID) -> Path:
    """The browser's MP4 for an output. Named by id only."""
    return folder_of(settings, round_id) / f"{output_id}.mp4"


def original_path(settings: Settings, round_id: UUID, clip_id: UUID) -> Path:
    """The browser's MP4 of the unscaled excerpt."""
    return folder_of(settings, round_id) / f"{clip_id}.mp4"


def create(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.RoundRequest
) -> schemas.Round:
    if len(set(request.engines)) != len(request.engines):
        raise Invalid("each engine can be in a round only once")
    engines.require_installed(session, settings, request.engines)
    cards.require_room(session, request.engines)
    round_ = Round(
        name=request.name,
        search=" ".join([request.name, *(clip.path for clip in request.clips)]),
        source_kind=request.source_kind,
        held_out=request.held_out,
        height=request.height,
        motion=request.motion,
        status="rendering",
    )
    for position, clip in enumerate(request.clips):
        source = media.resolve_video(settings, clip.root, clip.path)
        if clip.start_s >= probe.media_info(source).duration_s:
            raise Invalid(f"{clip.path} ends before {clip.start_s:g} s")
        round_.clips.append(
            Clip(
                position=position,
                root=clip.root,
                # One spelling of each path: previews look for it (services/previews.py).
                path=PurePosixPath(clip.path).as_posix(),
                start_s=clip.start_s,
                seconds=clip.seconds,
                outputs=[
                    Output(label=label, engine=name) for label, name in shuffled(request.engines)
                ],
            )
        )
    repo.add(session, round_)
    session.commit()
    try:
        for output in (output for clip in round_.clips for output in clip.outputs):
            dispatcher.render_output(output.public_id)
    except Unavailable:
        round_.status, round_.error = "failed", "the job queue was not reachable"
        session.commit()
        raise
    return to_wire(round_)


def get(session: Session, round_id: UUID) -> schemas.Round:
    round_ = repo.get(session, round_id)
    if round_ is None:
        raise NotFound("no such round")
    return _shown(session, round_)


def cancel(session: Session, round_id: UUID) -> schemas.Round:
    """The row lock is the one the worker takes to finish, so a cancel wins or comes too late."""
    round_ = repo.get(session, round_id, lock=True)
    if round_ is None:
        raise NotFound("no such round")
    if round_.status == "rendering":
        round_.status = "cancelled"
        for output in (output for clip in round_.clips for output in clip.outputs):
            if output.status in ("queued", "running"):
                output.status = "cancelled"
    elif round_.status != "cancelled":
        raise Conflict(f"the round is already {round_.status}")
    session.commit()
    return to_wire(round_)


def _shown(session: Session, round_: Round) -> schemas.Round:
    """Grades are not even read before the round is scored."""
    if round_.status != "scored":
        return to_wire(round_)
    return to_wire(round_, grades_repo.of_round(session, round_.id))


def page(session: Session, asked: schemas.RoundQuery) -> schemas.Page[schemas.RoundSummary]:
    limit = asked.limit
    rows = repo.page(
        session, asked.cursor, limit + 1, asked.q, asked.status, asked.source_kind, asked.media
    )
    items = [
        schemas.RoundSummary(
            id=row.public_id,
            name=row.name,
            media=row.media,
            source_kind=row.source_kind,
            held_out=row.held_out,
            status=row.status,
            created_at=aware(row.created_at),
        )
        for row in rows[:limit]
    ]
    return schemas.Page[schemas.RoundSummary](
        items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None
    )


def score(session: Session, round_id: UUID, scores: schemas.Scores) -> schemas.Round:
    """Save every output's score once; the round row is locked so only one save can win."""
    round_ = repo.get(session, round_id, lock=True)
    if round_ is None:
        raise NotFound("no such round")
    if round_.status != "ready":
        raise Conflict(
            "this round is already scored"
            if round_.status == "scored"
            else "this round is not ready to be scored"
        )
    outputs = {output.public_id: output for clip in round_.clips for output in clip.outputs}
    given = {item.output_id: item for item in scores.scores}
    if len(given) != len(scores.scores) or given.keys() != outputs.keys():
        raise Invalid("score every output of the round exactly once")
    for output_id, item in given.items():
        output = outputs[output_id]
        output.rank, output.severe, output.note = item.rank, item.severe, item.note
        output.same_picture = item.same_picture
    round_.status = "scored"
    session.commit()
    return _shown(session, round_)


def video_file(session: Session, settings: Settings, output_id: UUID) -> Path:
    row = repo.output_for_video(session, output_id)
    if row:
        round_id, round_status, output_status = row
        path = review_path(settings, round_id, output_id)
        if round_status in ("ready", "scored") and output_status == "done" and path.is_file():
            return path
    raise NotFound("no video for this output")


def original_file(session: Session, settings: Settings, clip_id: UUID) -> Path:
    row = repo.clip_for_original(session, clip_id)
    if row:
        round_id, round_status, original_status = row
        path = original_path(settings, round_id, clip_id)
        if round_status in repo.JUDGED and original_status == "done" and path.is_file():
            return path
    raise NotFound("no original for this clip")


def retry_originals(session: Session, dispatcher: Dispatcher, round_id: UUID) -> schemas.Round:
    """Make the originals that failed again. The sweep sends them later if the queue is away now."""
    round_ = repo.get(session, round_id)
    if round_ is None:
        raise NotFound("no such round")
    failed = [clip for clip in round_.clips if clip.original_status == "failed"]
    if round_.status in repo.JUDGED and failed:
        for clip in failed:
            clip.original_status = "queued"
        session.commit()
        if round_.media == "video":
            dispatcher.make_originals(round_.public_id)
    return _shown(session, round_)


def _original(round_: Round, clip: Clip) -> schemas.Original:
    if round_.status not in repo.JUDGED:
        return schemas.Original(status="queued")
    done = clip.original_status == "done" and clip.media == "video"
    return schemas.Original(
        status=clip.original_status,
        video_url=f"/api/clips/{clip.public_id}/original" if done else None,
    )


def _original_picture(round_: Round, clip: Clip) -> str | None:
    if round_.status not in repo.JUDGED or clip.original_status != "done":
        return None
    return f"/api/clips/{clip.public_id}/original/picture" if clip.media == "photo" else None


def _shown_at(clip: Clip, video: str, picture: str, done: bool) -> dict[str, str]:
    """Where the browser gets it, once it is there."""
    if not done:
        return {}
    return {"video_url": video} if clip.media == "video" else {"picture_url": picture}


def _shown_status(round_: Round) -> str:
    """One status for every output: which finished or failed first would hint at the engine."""
    if round_.status in ("ready", "scored"):
        return "done"
    if round_.status in ("failed", "cancelled"):
        return round_.status
    started = any(o.status != "queued" for clip in round_.clips for o in clip.outputs)
    return "running" if started else "queued"


def _grade(found: OutputGrade | None) -> schemas.Grade | None:
    if found is None:
        return None
    return schemas.Grade(
        score=None if found.grade is None else round(found.grade),
        version=found.version,
        flags=found.flags,
        parts=grading.parts(found.metrics, grading.load_rules(found.version)),
    )


def to_wire(round_: Round, grades: dict[int, OutputGrade] | None = None) -> schemas.Round:
    revealed = round_.status == "scored"
    grades = grades or {}
    status = _shown_status(round_)
    clips = [
        schemas.Clip(
            id=clip.public_id,
            source=f"{clip.root}/{clip.path}",
            start_s=clip.start_s,
            seconds=clip.seconds,
            area=area(clip),
            frame_rate=clip.frame_rate,
            original=_original(round_, clip),
            original_picture_url=_original_picture(round_, clip),
            outputs=[
                schemas.Output(
                    id=output.public_id,
                    label=output.label,
                    status=status,
                    **_shown_at(
                        clip,
                        f"/api/outputs/{output.public_id}/video",
                        f"/api/outputs/{output.public_id}/picture",
                        status == "done",
                    ),
                    engine=output.engine if revealed else None,
                    rank=output.rank if revealed else None,
                    severe=output.severe if revealed else None,
                    same_picture=output.same_picture if revealed else None,
                    note=output.note if revealed else None,
                    grade=_grade(grades.get(output.id)) if revealed else None,
                )
                for output in clip.outputs
            ],
        )
        for clip in round_.clips
    ]
    return schemas.Round(
        id=round_.public_id,
        name=round_.name,
        media=round_.media,
        source_kind=round_.source_kind,
        held_out=round_.held_out,
        status=round_.status,
        created_at=aware(round_.created_at),
        height=round_.height,
        motion=round_.motion,
        scale=round_.scale,
        clips=clips,
        error=round_.error if round_.status == "failed" else None,
        grade_status=round_.grade_status if revealed else None,
    )
