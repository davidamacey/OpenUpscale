"""The models the app offers: models/engines.tsv, which nothing else repeats, and the state of their files."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from functools import cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app import schemas
from app.config import REPO_ROOT, Settings
from app.models import ModelFile
from app.repositories import model_files
from app.repositories import state as worker_state
from app.services import own_models, weights
from app.services.errors import Invalid

CATALOGUE = REPO_ROOT / "models" / "engines.tsv"
READY = ("ready", "built-in")
Medium = Literal["video", "photo"]
# Of a model with several files, the first of these that one of them is in.
WORST_FIRST: tuple[schemas.ModelState, ...] = (
    "failed", "damaged", "removing", "downloading", "waiting", "checking", "missing", "ready",
)  # fmt: skip


# Workers that were seen this long before the last one are gone.
TOGETHER = timedelta(seconds=60)


class Described(BaseModel):
    """One row of the catalogue."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    # The names of its files in the manifest; without one it is part of the worker.
    weights: tuple[str, ...]
    scale: int
    min_lines: int
    cost: schemas.Cost
    # Graphics memory that has to be free, in GB; 0 for one that runs wherever the worker starts anything.
    needs_gb: int
    kinds: tuple[schemas.SourceKind, ...]
    good_for: str
    weak_at: str
    page: str
    licence_page: str | None
    licence: str
    # What it is offered for.
    media: tuple[Medium, ...]
    # clean: it keeps the size of a photo, and comes before one that enlarges.
    step: Literal["upscale", "clean"]
    # For photos, in pixels of the source: runner/tiles.py. 0 for a model that takes none.
    tile: int
    margin: int
    # The line that the licence asks for; empty where it asks for none.
    credit: str

    @field_validator("licence_page", mode="before")
    @classmethod
    def _none_when_empty(cls, value: str) -> str | None:
        return value or None

    @field_validator("kinds", "weights", "media", mode="before")
    @classmethod
    def _split(cls, value: str) -> list[str]:
        return [part for part in value.split(",") if part]


@cache
def catalogue() -> Mapping[str, Described]:
    """Raises for a wrong file, and the app asks at start."""
    return {row["id"]: Described(**row) for row in weights.read_table(CATALOGUE)}


def lacking(session: Session) -> dict[str, str]:
    """The models that no worker's installation can run, each with the reason."""
    workers = worker_state.workers(session)
    last = max((worker.seen_at for worker in workers), default=None)
    found = [worker.lacks or {} for worker in workers if last - worker.seen_at < TOGETHER]
    if not found:
        return {}
    return {name: why for name, why in found[0].items() if all(name in lacks for lacks in found)}


# What the pages do not get: which file, and what only photos need.
INSIDE = {"weights", "media", "step", "tile", "margin", "credit"}


def listing(
    session: Session, settings: Settings, medium: Medium | None = "video"
) -> list[schemas.Engine]:
    """The models for one medium; None: all."""
    files, rows = weights.manifest(settings), model_files.listing(session)
    lacks = lacking(session)
    found = []
    for engine in catalogue().values():
        if medium and medium not in engine.media:
            continue
        items = [files[name] for name in engine.weights if name in files]
        states = {item.name: weights.state(settings, item, rows.get(item.name)) for item in items}
        state = min(states.values(), key=WORST_FIRST.index, default="missing")
        if not engine.weights:
            state = "built-in"
        if engine.id in lacks:
            state = "unavailable"
        noted = (rows[name].note for name, its in states.items() if its == state and name in rows)
        found.append(
            schemas.Engine(
                **engine.model_dump(exclude=INSIDE),
                state=state,
                installed=state in READY,
                size_bytes=sum(item.size_bytes for item in items),
                bytes_done=_bytes_done(items, states, rows) if state == "downloading" else 0,
                note=lacks.get(engine.id)
                or (
                    next(filter(None, noted), None)
                    if state in ("ready", "damaged", "failed")
                    else None
                ),
                removable=state in ("ready", "damaged")
                and any(name in rows and rows[name].managed for name in states),
            )
        )
    own = own_models.listing(settings).items()
    return found + [
        own_models.card(engine, model)
        for engine, model in own
        if medium is None or medium in model.media
    ]


def _bytes_done(
    items: list[weights.Weights],
    states: dict[str, schemas.ModelState],
    rows: dict[str, ModelFile],
) -> int:
    whole = sum(item.size_bytes for item in items if states[item.name] == "ready")
    return whole + sum(rows[n].bytes_done for n, state in states.items() if state == "downloading")


def too_large(free_mb: int) -> list[str]:
    """The models that a card with this much free memory cannot run."""
    return [engine.id for engine in catalogue().values() if engine.needs_gb * 1024 > free_mb]


def require_known(settings: Settings, engine: str) -> None:
    known = catalogue().get(engine) or own_models.listing(settings).get(engine)
    if known is None or "video" not in known.media:
        raise Invalid(f"unknown engine: {engine}")


def require_installed(session: Session, settings: Settings, wanted: list[str]) -> None:
    offered = {engine.id: engine for engine in listing(session, settings)}
    for name in wanted:
        engine = offered.get(name)
        if engine is None:
            raise Invalid(f"unknown engine: {name}")
        if engine.state == "damaged":
            raise Invalid(f"a file of {engine.name} is damaged: download it again")
        if engine.state == "unavailable":
            raise Invalid(f"{engine.name} cannot run here: {engine.note}")
        if not engine.installed:
            raise Invalid(f"{engine.name} is not downloaded yet")
