"""What models/manifest.tsv lists, and whether it is in the model store."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app import schemas
from app.config import Settings

CORE = "core"
GRADING = "grading"
GRADING_FACES = "grading-faces"
State = Literal["off", "not-installed", "ready"]


@dataclass(frozen=True)
class Weights:
    name: str
    group: str
    file: str
    licence: str


def listed(settings: Settings, group: str) -> list[Weights]:
    lines = (settings.repo_root / "models" / "manifest.tsv").read_text().splitlines()
    rows = (line.split("\t") for line in lines if line and not line.startswith("#"))
    return [Weights(row[0], row[1], row[2], row[5]) for row in rows if row[1] == group]


def installed(settings: Settings, item: Weights) -> bool:
    return (settings.model_store_dir / item.file).is_file()


def _state(settings: Settings, wanted: bool, group: str) -> State:
    if not wanted:
        return "off"
    rows = listed(settings, group)
    return "ready" if rows and all(installed(settings, r) for r in rows) else "not-installed"


def grading(settings: Settings) -> schemas.Grading:
    return schemas.Grading(
        status=_state(settings, settings.ai_grade, GRADING),
        faces=_state(settings, settings.ai_grade and settings.ai_grade_faces, GRADING_FACES),
    )
