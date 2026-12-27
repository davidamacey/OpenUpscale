"""The models the app offers: models/engines.tsv, which nothing else repeats, and the state of their files."""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app import schemas
from app.config import REPO_ROOT, Settings
from app.models import ModelFile
from app.repositories import model_files
from app.services import own_models, weights
from app.services.errors import Invalid

CATALOGUE = REPO_ROOT / "models" / "engines.tsv"
READY = ("ready", "built-in")
# Of a model with several files, the first of these that one of them is in.
WORST_FIRST: tuple[schemas.ModelState, ...] = (
    "failed", "damaged", "removing", "downloading", "waiting", "checking", "missing", "ready",
)  # fmt: skip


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

    @field_validator("licence_page", mode="before")
    @classmethod
    def _none_when_empty(cls, value: str) -> str | None:
        return value or None

    @field_validator("kinds", "weights", mode="before")
    @classmethod
    def _split(cls, value: str) -> list[str]:
        return [part for part in value.split(",") if part]


@cache
def catalogue() -> Mapping[str, Described]:
    """Raises for a wrong file, and the app asks at start."""
    return {row["id"]: Described(**row) for row in weights.read_table(CATALOGUE)}


def listing(session: Session, settings: Settings) -> list[schemas.Engine]:
    files, rows = weights.manifest(settings), model_files.listing(session)
    found = []
    for engine in catalogue().values():
        items = [files[name] for name in engine.weights if name in files]
        states = {item.name: weights.state(settings, item, rows.get(item.name)) for item in items}
        state = min(states.values(), key=WORST_FIRST.index, default="missing")
        if not engine.weights:
            state = "built-in"
        noted = (rows[name].note for name, its in states.items() if its == state and name in rows)
        found.append(
            schemas.Engine(
                **engine.model_dump(exclude={"weights"}),
                state=state,
                installed=state in READY,
                size_bytes=sum(item.size_bytes for item in items),
                bytes_done=_bytes_done(items, states, rows) if state == "downloading" else 0,
                note=next(filter(None, noted), None)
                if state in ("ready", "damaged", "failed")
                else None,
                removable=state in ("ready", "damaged")
                and any(name in rows and rows[name].managed for name in states),
            )
        )
    own = own_models.listing(settings).items()
    return found + [own_models.card(engine, model) for engine, model in own]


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
    if engine not in catalogue() and engine not in own_models.listing(settings):
        raise Invalid(f"unknown engine: {engine}")


def require_installed(session: Session, settings: Settings, wanted: list[str]) -> None:
    offered = {engine.id: engine for engine in listing(session, settings)}
    for name in wanted:
        engine = offered.get(name)
        if engine is None:
            raise Invalid(f"unknown engine: {name}")
        if engine.state == "damaged":
            raise Invalid(f"a file of {engine.name} is damaged: download it again")
        if not engine.installed:
            raise Invalid(f"{engine.name} is not downloaded yet")
