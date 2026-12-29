"""What models/manifest.tsv lists, and what is known of each file in the model store.

A file is ready only while it is the one whose checksum was right: the worker notes its size and time then
(worker/model_files.py), and a file that differs from the note is checked again.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import ModelFile
from app.repositories import model_files as repo

CORE = "core"
PHOTO = "photo"
# For a comparison: used where it is there, and never part of an installation.
PHOTO_TRIAL = "photo-trial"
GRADING = "grading"
GRADING_FACES = "grading-faces"
AT_WORK: dict[str | None, schemas.ModelState] = {
    "download": "downloading",
    "check": "checking",
    "remove": "removing",
}


@dataclass(frozen=True)
class Weights:
    name: str
    group: str
    file: str
    sha256: str
    size_bytes: int


def read_table(path: Path) -> list[dict[str, str]]:
    """The rows of a file in models/, whose first line names the columns after a #."""
    lines = path.read_text().removeprefix("# ").splitlines()
    return list(csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))


def manifest(settings: Settings) -> dict[str, Weights]:
    rows = read_table(settings.repo_root / "models" / "manifest.tsv")
    return {
        row["name"]: Weights(
            row["name"], row["group"], row["file"], row["sha256"], int(row["bytes"])
        )
        for row in rows
    }


def in_groups(settings: Settings, *groups: str) -> list[Weights]:
    return [item for item in manifest(settings).values() if item.group in groups]


def wanted_groups(settings: Settings) -> list[str]:
    """Of the files that this app needs, as it is set up."""
    faces = [GRADING_FACES] if settings.ai_grade and settings.ai_grade_faces else []
    return [CORE, PHOTO, *([GRADING] if settings.ai_grade else []), *faces]


def on_disk(settings: Settings, item: Weights) -> tuple[int, int] | None:
    """(size, time) of the file in the store."""
    path = settings.model_store_dir / item.file
    try:
        found = path.stat()
    except OSError:
        return None
    return (found.st_size, found.st_mtime_ns) if path.is_file() else None


def state(settings: Settings, item: Weights, row: ModelFile | None) -> schemas.ModelState:
    if row and row.status == "queued":
        return "waiting"
    if row and row.status == "running":
        whole = row.task == "download" and row.bytes_done >= item.size_bytes
        return "checking" if whole else AT_WORK[row.task]
    found = on_disk(settings, item)
    if row and row.status == "failed" and found in (None, (row.size_bytes, row.mtime_ns)):
        return "failed"
    if found is None:
        return "missing"
    if row is None or found != (row.size_bytes, row.mtime_ns):
        return "checking"
    return "ready" if row.status == "ready" else "damaged"


def grading(session: Session, settings: Settings) -> schemas.Grading:
    rows = repo.listing(session)

    def of(wanted: bool, group: str) -> str:
        if not wanted:
            return "off"
        items = in_groups(settings, group)
        ready = items and all(state(settings, i, rows.get(i.name)) == "ready" for i in items)
        return "ready" if ready else "not-installed"

    return schemas.Grading(
        status=of(settings.ai_grade, GRADING),
        faces=of(settings.ai_grade and settings.ai_grade_faces, GRADING_FACES),
    )
