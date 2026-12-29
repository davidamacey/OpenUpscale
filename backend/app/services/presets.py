"""Presets: the built-in ones of presets.toml, which nobody can change, and the ones people save.

A preset for a kind of source uses the model judged best for that kind, and until one is judged a suggestion.
"""

from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Preset
from app.repositories import presets as repo
from app.repositories import state
from app.services import engines, options
from app.services.errors import Conflict, NotFound

FILE = Path(__file__).resolve().parents[1] / "presets.toml"
MAX_OWN = 50
GONE = "A model that is gone"
BASIS = {
    "judged": "Judged best by you",
    "suggested": "Suggested, not judged yet",
    "chosen": "Chosen in this preset",
}


class BuiltIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    source_kind: schemas.SourceKind | None = None
    engine: str
    height: schemas.Height
    motion: schemas.Motion = "auto"
    aspect: schemas.Aspect = "source"
    cleanup: schemas.Cleanup = []
    output_settings: schemas.OutputSettings = schemas.OutputSettings()
    roots: tuple[str, ...] = ()


@cache
def built_in() -> dict[str, BuiltIn]:
    """Raises for a wrong file, and the app asks at start."""
    rows = [BuiltIn(**row) for row in tomllib.loads(FILE.read_text())["preset"]]
    found = {row.id: row for row in rows}
    unknown = {row.engine for row in rows} - engines.catalogue().keys()
    if unknown or len(found) != len(rows):
        raise ValueError(f"{FILE.name}: unknown models {sorted(unknown)} or an id used twice")
    return found


def _suggested(source_kind: str | None) -> str:
    kinds = {row.source_kind: row.engine for row in built_in().values()}
    return kinds[source_kind]


def _summary(
    model: str,
    height: int,
    aspect: str,
    cleanup: list[str],
    written: schemas.OutputSettings,
) -> str:
    codec = options.CODECS[written.codec][0]
    container = options.CONTAINERS[written.container][0]
    shape = "" if aspect == "source" else f" in {aspect}"
    cleaned = "".join(f", {options.CLEANUPS[step][0].lower()}" for step in cleanup)
    return f"{model} to {height}p{shape}{cleaned}, {codec} in {container}"


def _wire(
    row: BuiltIn | Preset, judged: dict[str, str], offered: dict[str, schemas.Engine]
) -> schemas.Preset:
    own = isinstance(row, Preset)
    fixed = row.engine if own or row.source_kind is None else None
    if fixed:
        engine, basis = fixed, "chosen"
    elif row.source_kind in judged:
        engine, basis = judged[row.source_kind], "judged"
    else:
        engine, basis = _suggested(row.source_kind), "suggested"
    written = schemas.OutputSettings.model_validate(row.output_settings)
    # An own model can be deleted from the store.
    used = offered.get(engine)
    name = used.name if used else GONE
    return schemas.Preset(
        id=str(row.public_id) if own else row.id,
        built_in=not own,
        name=row.name,
        source_kind=row.source_kind,
        engine=fixed,
        height=row.height,
        motion=row.motion,
        aspect=row.aspect,
        cleanup=row.cleanup,
        output_settings=written,
        uses=engine,
        basis=basis,
        basis_label=BASIS[basis],
        installed=used is not None and used.installed,
        summary=_summary(name, row.height, row.aspect, row.cleanup, written),
        roots=[] if own else list(row.roots),
    )


def _context(session: Session, settings: Settings) -> tuple[dict, dict]:
    judged = {kind: engine for kind, engine, _ in state.profiles(session)}
    return judged, {engine.id: engine for engine in engines.listing(session, settings)}


def listing(session: Session, settings: Settings) -> list[schemas.Preset]:
    found = _context(session, settings)
    rows = [*built_in().values(), *repo.listing(session, MAX_OWN)]
    return [_wire(row, *found) for row in rows]


def _own(session: Session, preset_id: str, *, lock: bool = False) -> Preset:
    if preset_id in built_in():
        raise Conflict("a built-in preset cannot be changed: save a copy")
    try:
        row = repo.get(session, UUID(preset_id), lock=lock)
    except ValueError:
        row = None
    if row is None:
        raise NotFound("no such preset")
    return row


def get(session: Session, settings: Settings, preset_id: str) -> schemas.Preset:
    row = built_in().get(preset_id) or _own(session, preset_id)
    return _wire(row, *_context(session, settings))


def summary(
    session: Session, settings: Settings, preset_id: str, own: schemas.Overrides
) -> schemas.PresetSummary:
    """What will be made with the preset and these changes to it, in one line."""
    preset = get(session, settings, preset_id)
    offered = {engine.id: engine for engine in engines.listing(session, settings)}
    used = offered.get(own.engine or preset.uses)
    return schemas.PresetSummary(
        summary=_summary(
            used.name if used else GONE,
            own.height or preset.height,
            own.aspect or preset.aspect,
            preset.cleanup if own.cleanup is None else own.cleanup,
            own.output_settings or preset.output_settings,
        )
    )


def _save(session: Session, settings: Settings, row: Preset) -> schemas.Preset:
    if row.engine:
        engines.require_known(settings, row.engine)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("there is a preset with that name already") from error
    return _wire(row, *_context(session, settings))


def create(session: Session, settings: Settings, request: schemas.PresetRequest) -> schemas.Preset:
    if len(repo.listing(session, MAX_OWN)) == MAX_OWN:
        raise Conflict(f"there are {MAX_OWN} presets already: delete one first")
    _refuse_built_in_name(request.name)
    row = Preset(**request.model_dump())
    repo.add(session, row)
    return _save(session, settings, row)


def update(
    session: Session, settings: Settings, preset_id: str, request: schemas.PresetRequest
) -> schemas.Preset:
    row = _own(session, preset_id, lock=True)
    _refuse_built_in_name(request.name)
    for name, value in request.model_dump().items():
        setattr(row, name, value)
    return _save(session, settings, row)


def remove(session: Session, preset_id: str) -> None:
    repo.remove(session, _own(session, preset_id, lock=True))
    session.commit()


def _refuse_built_in_name(name: str) -> None:
    if name.casefold() in {row.name.casefold() for row in built_in().values()}:
        raise Conflict("a built-in preset has that name already")
