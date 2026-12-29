"""Saved settings for photos. One of them can be what the page starts with."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas, schemas_photos
from app.config import Settings
from app.models import Preferences, Preset
from app.repositories import presets as repo
from app.repositories import state
from app.schemas_photo_values import PhotoSettings
from app.services import engines, photo_options
from app.services.errors import Conflict, NotFound
from app.services.presets import MAX_OWN


def _wire(
    row: Preset, uses: str, offered: dict[str, schemas.Engine], wanted: Preferences
) -> schemas_photos.PhotoPreset:
    settings = PhotoSettings.model_validate(row.photo_settings)
    # An own model can be deleted from the store.
    used = offered.get(uses)
    written = photo_options.FORMATS[settings.format][0]
    made = photo_options.in_words(
        used.name if used else "A model that is gone", row.scale, settings
    )
    return schemas_photos.PhotoPreset(
        id=row.public_id,
        name=row.name,
        default=wanted.default_photo_preset == str(row.public_id),
        scale=row.scale,
        kind=row.source_kind,
        engine=row.engine,
        settings=settings,
        uses=uses,
        installed=used is not None and used.installed,
        summary=f"{made}, {'same file type' if settings.format == 'same' else written}",
    )


def _shown(
    session: Session, settings: Settings, rows: list[Preset]
) -> list[schemas_photos.PhotoPreset]:
    offered = {engine.id: engine for engine in engines.listing(session, settings)}
    best = {kind: photo_options.best(session, kind) for kind in {row.source_kind for row in rows}}
    wanted = state.preferences(session)
    return [_wire(row, row.engine or best[row.source_kind], offered, wanted) for row in rows]


def listing(session: Session, settings: Settings) -> list[schemas_photos.PhotoPreset]:
    return _shown(session, settings, repo.listing(session, MAX_OWN, "photo"))


def _found(session: Session, preset_id: UUID) -> Preset:
    row = repo.get(session, preset_id, lock=True, media="photo")
    if row is None:
        raise NotFound("no such preset")
    return row


def _save(
    session: Session, settings: Settings, row: Preset, asked: schemas_photos.PhotoPresetRequest
) -> schemas_photos.PhotoPreset:
    if asked.engine:
        engines.require_known(settings, asked.engine, "photo")
    row.name, row.source_kind, row.engine = asked.name, asked.kind, asked.engine
    row.scale, row.photo_settings = asked.scale, asked.settings.model_dump()
    try:
        session.flush()
        _set_default(session, row, asked.default)
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("there is a preset with that name already, for photos or videos") from error
    return _shown(session, settings, [row])[0]


def _set_default(session: Session, row: Preset, wanted: bool) -> None:
    preferences = state.preferences(session, lock=True)
    if wanted:
        preferences.default_photo_preset = str(row.public_id)
    elif preferences.default_photo_preset == str(row.public_id):
        preferences.default_photo_preset = None


def create(
    session: Session, settings: Settings, asked: schemas_photos.PhotoPresetRequest
) -> schemas_photos.PhotoPreset:
    if len(repo.listing(session, MAX_OWN, "photo")) == MAX_OWN:
        raise Conflict(f"there are {MAX_OWN} presets already: delete one first")
    row = Preset(media="photo")
    repo.add(session, row)
    with session.no_autoflush:
        return _save(session, settings, row, asked)


def update(
    session: Session, settings: Settings, preset_id: UUID, asked: schemas_photos.PhotoPresetRequest
) -> schemas_photos.PhotoPreset:
    return _save(session, settings, _found(session, preset_id), asked)


def remove(session: Session, preset_id: UUID) -> None:
    row = _found(session, preset_id)
    _set_default(session, row, wanted=False)
    repo.remove(session, row)
    session.commit()
