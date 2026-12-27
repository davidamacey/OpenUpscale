"""Does the AI grade order versions as the owner does? Measured on scored held-out clips only.

Within a clip every two versions he ranked differently are a pair. A tie in the grade counts half. Pairs are
averaged per clip, then over clips; the range is a bootstrap over titles, because clips of one title are alike.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Callable
from itertools import combinations
from statistics import fmean

from sqlalchemy import Row
from sqlalchemy.orm import Session

from app import schemas
from app.repositories import grades
from app.services import grading

# Starting values from docs/design/quality_scoring_plan.md.
MIN_CLIPS = 24
MIN_TITLES = 8
MIN_KIND_CLIPS = 8
MIN_AGREEMENT = 0.75
MIN_LOW = 0.65
MIN_SEVERE = 10
MIN_SEVERE_FLAGGED = 0.8
RESAMPLES = 2000

Order = Callable[[Row], float]


def _title(row: Row) -> tuple[str, str]:
    """The show or film: the first folder under the media root, or the file itself."""
    return row.root, row.path.split("/", 1)[0]


def _by_clip(rows: list[Row]) -> dict[int, list[Row]]:
    clips = defaultdict(list)
    for row in rows:
        clips[row.clip].append(row)
    return clips


def clip_agreement(rows: list[Row], order: Order) -> tuple[float, int] | None:
    """(share of pairs ordered as the owner did, pairs); None when he ranked them all alike."""
    marks = []
    for one, other in combinations(rows, 2):
        if one.rank == other.rank:
            continue
        better, worse = (one, other) if one.rank < other.rank else (other, one)
        gap = order(better) - order(worse)
        marks.append(1.0 if gap > 0 else 0.5 if gap == 0 else 0.0)
    return (fmean(marks), len(marks)) if marks else None


def _agreement(clips: dict[int, list[Row]], order: Order) -> float:
    found = [clip_agreement(rows, order) for rows in clips.values()]
    return fmean(share for share, _ in filter(None, found))


def bootstrap_range(by_title: list[list[float]]) -> tuple[float, float] | None:
    """The middle 95 percent over resampled titles. One title says nothing about others."""
    if len(by_title) < 2:
        return None
    # Seeded: the same rounds always show the same range.
    chance = random.Random(0)
    sums = [(sum(shares), len(shares)) for shares in by_title]
    means = []
    for _ in range(RESAMPLES):
        drawn = chance.choices(sums, k=len(sums))
        means.append(sum(total for total, _ in drawn) / sum(count for _, count in drawn))
    means.sort()
    return means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def _simple_rules(rows: list[Row]) -> list[Order]:
    """What the combined grade has to beat: one measurement alone, or the model that usually wins."""
    rules = grading.load_rules()

    def alone(name: str) -> Order:
        return lambda row: rules.grade[name].sign * row.metrics[name]["delta"]

    # Sum and count of an engine's ranks: over all clips, and in one clip.
    everywhere: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    in_clip: dict[tuple[str, int], list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        for total in (everywhere[row.engine], in_clip[row.engine, row.clip]):
            total[0] += row.rank
            total[1] += 1

    def usual_winner(row: Row) -> float:
        # Without the clip in question, or it would predict itself.
        ranks, count = everywhere[row.engine]
        own_ranks, own_count = in_clip[row.engine, row.clip]
        others = count - own_count
        return -(ranks - own_ranks) / others if others else 0.0

    return [alone("arniqa"), alone("uvq"), alone("sharpness"), usual_winner]


def measure(rows: list[Row], kind: schemas.SourceKind | None = None) -> schemas.Agreement:
    """rows: graded, scored, held-out outputs."""
    clips = _by_clip(rows)
    found = {clip: clip_agreement(own, lambda row: row.grade) for clip, own in clips.items()}
    judged = {clip: marks for clip, marks in found.items() if marks}
    by_title = defaultdict(list)
    for clip, (share, _) in judged.items():
        by_title[_title(clips[clip][0])].append(share)
    agreement = fmean(share for share, _ in judged.values()) if judged else None
    bounds = bootstrap_range(list(by_title.values()))
    severe = [row for row in rows if row.severe]
    severe_flagged = sum(1 for row in severe if row.flags)
    trusted = (
        bounds is not None
        and len(judged) >= MIN_CLIPS
        and len(by_title) >= MIN_TITLES
        and agreement >= MIN_AGREEMENT
        and bounds[0] > MIN_LOW
        and len(severe) >= MIN_SEVERE
        and severe_flagged >= MIN_SEVERE_FLAGGED * len(severe)
        and all(agreement > _agreement(clips, order) for order in _simple_rules(rows))
    )
    return schemas.Agreement(
        source_kind=kind,
        pairs=sum(pairs for _, pairs in judged.values()),
        clips=len(judged),
        titles=len(by_title),
        agreement=agreement,
        low=bounds[0] if bounds else None,
        high=bounds[1] if bounds else None,
        severe=len(severe),
        severe_flagged=severe_flagged,
        wrongly_flagged=sum(1 for row in rows if row.flags and not row.severe),
        trusted=trusted,
    )


def listing(session: Session) -> list[schemas.Agreement]:
    """Every kind together first, then each kind that has clips."""
    rows = [
        row
        for row in grades.judged(session, grading.CURRENT_VERSION)
        if row.held_out and row.grade is not None
    ]
    overall = measure(rows)
    found = [overall]
    for kind in sorted({row.source_kind for row in rows}):
        own = measure([row for row in rows if row.source_kind == kind], kind)
        # A kind is never trusted by itself: it needs enough clips and the overall result.
        own.trusted = (
            overall.trusted and own.clips >= MIN_KIND_CLIPS and own.agreement >= MIN_AGREEMENT
        )
        found.append(own)
    return found
