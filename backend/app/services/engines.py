"""The models the app offers: models/engines.tsv, which nothing else repeats, and the state of their files."""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app import schemas
from app.config import REPO_ROOT, Settings
from app.repositories import model_files
from app.services import weights
from app.services.errors import Invalid

CATALOGUE = REPO_ROOT / "models" / "engines.tsv"
READY = ("ready", "built-in")


class Described(BaseModel):
    """One row of the catalogue."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    # The name of its file in the manifest; without one it is part of the worker.
    weights: str | None
    scale: int
    min_lines: int
    cost: schemas.Cost
    kinds: tuple[schemas.SourceKind, ...]
    good_for: str
    weak_at: str
    page: str
    licence_page: str | None
    licence: str

    @field_validator("weights", "licence_page", mode="before")
    @classmethod
    def _none_when_empty(cls, value: str) -> str | None:
        return value or None

    @field_validator("kinds", mode="before")
    @classmethod
    def _split(cls, value: str) -> list[str]:
        return value.split(",")


@cache
def catalogue() -> Mapping[str, Described]:
    """Raises for a wrong file, and the app asks at start."""
    return {row["id"]: Described(**row) for row in weights.read_table(CATALOGUE)}


def listing(session: Session, settings: Settings) -> list[schemas.Engine]:
    files, rows = weights.manifest(settings), model_files.listing(session)
    found = []
    for engine in catalogue().values():
        item = files.get(engine.weights or "")
        row = rows.get(engine.weights or "")
        state = "built-in"
        if engine.weights:
            state = weights.state(settings, item, row) if item else "missing"
        found.append(
            schemas.Engine(
                **engine.model_dump(exclude={"weights"}),
                state=state,
                installed=state in READY,
                size_bytes=item.size_bytes if item else 0,
                bytes_done=row.bytes_done if row and state == "downloading" else 0,
                note=row.note if row and state in ("ready", "damaged", "failed") else None,
                removable=bool(row and row.managed and state in ("ready", "damaged")),
            )
        )
    return found


def require_known(engine: str) -> None:
    if engine not in catalogue():
        raise Invalid(f"unknown engine: {engine}")


def require_installed(session: Session, settings: Settings, wanted: list[str]) -> None:
    offered = {engine.id: engine for engine in listing(session, settings)}
    for name in wanted:
        require_known(name)
        engine = offered[name]
        if engine.state == "damaged":
            raise Invalid(f"the file of {engine.name} is damaged: download it again")
        if not engine.installed:
            raise Invalid(f"{engine.name} is not downloaded yet")
