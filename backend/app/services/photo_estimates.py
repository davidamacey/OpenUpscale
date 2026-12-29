"""How long photos take and how large their results are, from the ones that were made here before."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import PurePath

from sqlalchemy.orm import Session

from app import schemas
from app.repositories import photos as repo
from app.schemas_photo_values import PhotoSettings
from app.services import cards
from photos.formats import SUFFIXES

# Finished photos that are looked at.
RECENT = 200
# Other work on the card, and pictures that take longer or are harder to compress.
TIME_RANGE = (0.8, 1.5)
SIZE_RANGE = (0.6, 1.6)
Work = tuple[str, int, str | None]


def _range(value: float, factors: tuple[float, float]) -> schemas.Range:
    low, high = (round(value * factor) for factor in factors)
    return schemas.Range(low=low, high=max(high, 1))


def _written(suffix: str, settings: PhotoSettings) -> tuple[str, int]:
    """What the size depends on: a PNG has no quality."""
    return suffix, settings.quality if suffix == SUFFIXES["jpeg"] else 0


def from_part(seconds: float, share: float) -> schemas.Range:
    """A part took so long, and the whole is so many times larger. The same models run over it, but what is done once
    for each photo is counted too often."""
    return schemas.Range(
        low=round(max(seconds, seconds * share * 0.5)), high=round(seconds * share * 1.3)
    )


class Rates:
    """Seconds for each pixel of a source, and bytes for each pixel of a result."""

    def __init__(self, session: Session) -> None:
        spent: dict[Work, list[tuple[float, int]]] = defaultdict(list)
        written: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)
        before: dict[str | None, datetime] = {}
        for row in sorted(repo.recent(session, RECENT), key=lambda row: row.finished_at):
            if not row.pixels:
                continue
            # Photos overlap: one is read while another is on the card. Only what it adds counts.
            start = max(row.started_at, before.get(row.worker, row.started_at))
            before[row.worker] = max(row.finished_at, start)
            seconds = max(0.0, (row.finished_at - start).total_seconds())
            spent[row.engine, row.scale, row.clean].append((seconds, row.pixels))
            settings = PhotoSettings.model_validate(row.photo_settings)
            made = _written(PurePath(row.target).suffix, settings)
            written[made].append((row.output_bytes, row.pixels * row.scale**2))
        self._seconds = {work: _each(found) for work, found in spent.items()}
        self._bytes = {made: _each(found) for made, found in written.items()}

    def seconds(self, work: Work, pixels: int) -> float | None:
        each = self._seconds.get(work)
        return None if each is None else each * pixels

    def time(self, work: Work, pixels: int, working: int = 1) -> schemas.Range | None:
        """With so many cards at it."""
        seconds = self.seconds(work, pixels)
        return None if seconds is None else _range(seconds / max(1, working), TIME_RANGE)

    def size(
        self, scale: int, settings: PhotoSettings, photos: Iterable[tuple[str, int]]
    ) -> schemas.Range | None:
        """Of the results of these: (extension of the result, pixels of the source)."""
        total = 0.0
        for suffix, pixels in photos:
            each = self._bytes.get(_written(suffix, settings))
            if each is None:
                return None
            total += each * pixels * scale**2
        return _range(total, SIZE_RANGE)


def _each(found: list[tuple[float, int]]) -> float:
    return sum(amount for amount, _ in found) / sum(pixels for _, pixels in found)


def waiting_s(session: Session) -> float | None:
    """Of all photos that wait, on one card; None while one of them has no estimate."""
    rates, total = Rates(session), 0.0
    for engine, scale, clean, pixels, unread in repo.waiting_by_recipe(session):
        seconds = rates.seconds((engine, scale, clean), pixels)
        if seconds is None or unread:
            return None
        total += seconds
    return total


def working(session: Session) -> int:
    return sum(cards.is_open(card) for card in cards.listing(session))
