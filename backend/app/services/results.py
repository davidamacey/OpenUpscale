"""Results over scored rounds, and the profile chosen for each kind of source."""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.repositories import grades, rounds, state
from app.services import engines, grading
from app.services.errors import Invalid, NotFound

# Roadmap acceptance rule: six of eight held-out clips, no severe defect.
MIN_HELD_OUT_CLIPS = 8
WIN_SHARE = 6 / 8


def passes(held_out_clips: int, held_out_wins: int, severe: int) -> bool:
    return (
        held_out_clips >= MIN_HELD_OUT_CLIPS
        and held_out_wins >= WIN_SHARE * held_out_clips
        and severe == 0
    )


def listing(session: Session) -> list[schemas.Result]:
    graded = defaultdict(list)
    for row in grades.graded(session, grading.CURRENT_VERSION):
        if row.grade is not None:
            graded[row.source_kind, row.engine].append(row)
    return [
        schemas.Result(
            source_kind=row.source_kind,
            engine=row.engine,
            clips=row.clips,
            wins=row.wins,
            held_out_clips=row.held_out_clips,
            held_out_wins=row.held_out_wins,
            severe=row.severe,
            passes=passes(row.held_out_clips, row.held_out_wins, row.severe),
            graded_clips=len(own := graded[row.source_kind, row.engine]),
            median_grade=round(median(g.grade for g in own)) if own else None,
            flagged_clips=sum(1 for g in own if g.flags),
        )
        for row in rounds.results(session)
    ]


def profiles(session: Session) -> list[schemas.Profile]:
    return [
        schemas.Profile(source_kind=kind, engine=engine, round_id=round_id)
        for kind, engine, round_id in state.profiles(session)
    ]


def set_profile(
    session: Session, settings: Settings, source_kind: str, request: schemas.ProfileRequest
) -> schemas.Profile:
    engines.require_known(settings, request.engine, engines.medium_of(source_kind))
    round_key = None
    if request.round_id:
        found = rounds.key_of(session, request.round_id)
        if found is None:
            raise NotFound("no such round")
        round_key, status, kind = found
        if status != "scored" or kind != source_kind:
            raise Invalid("the round must be scored and of the same kind of source")
    state.save_profile(session, source_kind, request.engine, round_key)
    session.commit()
    return schemas.Profile(
        source_kind=source_kind, engine=request.engine, round_id=request.round_id
    )
