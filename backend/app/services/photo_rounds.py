"""Blind rounds of photos: the same area from each model. What they share with those of videos is in rounds.py."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas, schemas_photos
from app.config import Settings
from app.models import Clip, Output, Round
from app.repositories import rounds as repo
from app.services import engines, media, photo_areas, photo_files, rounds
from app.services.errors import Invalid, NotFound


def picture_path(settings: Settings, round_id: UUID, name: UUID) -> Path:
    """The browser's picture of an output, or of the original of a clip. Named by id only."""
    return rounds.folder_of(settings, round_id) / f"{name}.webp"


def create(
    session: Session, settings: Settings, request: schemas_photos.PhotoRoundRequest
) -> schemas.Round:
    """Stored; the lane of a card finds it by itself (worker/photos.py)."""
    if len(set(request.engines)) != len(request.engines):
        raise Invalid("each engine can be in a round only once")
    engines.require_installed(session, settings, request.engines, "photo")
    round_ = Round(
        name=request.name,
        search=" ".join([request.name, *(clip.path for clip in request.clips)]),
        media="photo",
        source_kind=request.source_kind,
        held_out=request.held_out,
        scale=request.scale,
        status="rendering",
    )
    for position, clip in enumerate(request.clips):
        facts = photo_files.facts(settings, media.resolve_photo(settings, clip.root, clip.path))
        photo_areas.require_inside(clip.area, facts)
        round_.clips.append(
            Clip(
                position=position,
                root=clip.root,
                # One spelling of each path: previews look for it.
                path=PurePosixPath(clip.path).as_posix(),
                media="photo",
                **photo_areas.columns(clip.area),
                outputs=[
                    Output(label=label, engine=name)
                    for label, name in rounds.shuffled(request.engines)
                ],
            )
        )
    repo.add(session, round_)
    session.commit()
    return rounds.to_wire(round_)


def picture_file(session: Session, settings: Settings, output_id: UUID) -> Path:
    row = repo.output_for_video(session, output_id)
    if row:
        round_id, round_status, output_status = row
        path = picture_path(settings, round_id, output_id)
        if round_status in repo.JUDGED and output_status == "done" and path.is_file():
            return path
    raise NotFound("no picture for this output")


def original_file(session: Session, settings: Settings, clip_id: UUID) -> Path:
    row = repo.clip_for_original(session, clip_id)
    if row:
        round_id, round_status, original_status = row
        path = picture_path(settings, round_id, clip_id)
        if round_status in repo.JUDGED and original_status == "done" and path.is_file():
            return path
    raise NotFound("no original for this clip")
