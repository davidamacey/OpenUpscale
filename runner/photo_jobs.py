"""One photo to enlarge, as a line of JSON: what the command line, the web app's worker and the two programs say.

No library that opens pictures may be imported here: upscale_photos.py has to live on when one of them crashes.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from photos.formats import OUTPUT_FORMATS, SUFFIXES

SCALES = (2, 4)
# The models that clean a photo before it is enlarged, by what they remove.
CLEANERS = {"jpeg": "dejpg", "noise": "scunet"}


@dataclass(frozen=True)
class Area:
    """A part of the photo, in pixels of the source once it is upright."""

    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Job:
    id: str
    source: Path
    # What is written gives it its extension: a HEIC becomes a JPEG, or a PNG when it has transparency.
    target: Path
    engine: str
    scale: int = 2
    clean: str | None = None
    format: str = "same"
    quality: int = 95
    location: bool = True
    # Only this part, for a preview: the result then has no metadata.
    area: Area | None = None

    def __post_init__(self) -> None:
        """Raises ValueError."""
        allowed: tuple[tuple[str, Any, tuple], ...] = (
            ("scale", self.scale, SCALES),
            ("clean", self.clean, (None, *CLEANERS)),
            ("format", self.format, OUTPUT_FORMATS),
            ("quality", self.quality, tuple(range(1, 101))),
            ("location", self.location, (True, False)),
        )
        for name, value, values in allowed:
            if value not in values:
                raise ValueError(f"{name} cannot be {value!r}")
        if not self.source.is_absolute() or not self.target.is_absolute():
            raise ValueError("source and target must be absolute paths")

    @property
    def chain(self) -> tuple[str, ...]:
        """The models, in their order."""
        return (*((CLEANERS[self.clean],) if self.clean else ()), self.engine)

    def named(self, suffix: str) -> Path:
        """The target with the extension of what is written."""
        if self.target.suffix.lower() in SUFFIXES.values():
            return self.target.with_suffix(suffix)
        return self.target.with_name(self.target.name + suffix)

    def settings(self, suffix: str) -> str:
        """What the name of the result does not say, for its history. The size tells one source from another."""
        said = {"clean": self.clean or "no", "location": "yes" if self.location else "no"}
        if suffix == SUFFIXES["jpeg"]:
            said["quality"] = str(self.quality)
        said["source"] = f"{self.source.stat().st_size} bytes"
        return "; ".join(f"{name}={value}" for name, value in said.items())

    def line(self) -> str:
        row = {**vars(self), "source": os.fspath(self.source), "target": os.fspath(self.target)}
        row["area"] = vars(self.area) if self.area else None
        return json.dumps(row) + "\n"


def parse(line: str | bytes) -> Job:
    """Raises ValueError with what is wrong."""
    try:
        row = json.loads(line)
        if not isinstance(row["id"], str):
            raise TypeError("id must be text")
        area = Area(**row["area"]) if row.get("area") else None
        return Job(
            **{**row, "source": Path(row["source"]), "target": Path(row["target"]), "area": area}
        )
    except (KeyError, TypeError) as error:
        raise ValueError(f"not a job: {error!r}") from error
