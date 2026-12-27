"""Queries on AI grades. Callers read them for scored rounds only."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.models import Clip, Output, OutputGrade, Round
from app.repositories.lease import Gone

# Newest outputs first; far more than one person will judge.
MAX_JUDGED = 20_000


def claim(session: Session, public_id: UUID, worker: str, now: datetime) -> bool:
    """Compare-and-set, so a task delivered twice grades once. Index: uq_rounds_public_id."""
    result = session.execute(
        update(Round)
        .where(Round.public_id == public_id, Round.grade_status == "queued")
        .values(grade_status="running", worker=worker, heartbeat_at=now)
    )
    return result.rowcount == 1


def renew(session: Session, round_key: int, worker: str, now: datetime) -> bool:
    """Say that the round is still being graded. False when another worker took it over. Index: pk_rounds."""
    result = session.execute(
        update(Round)
        .where(Round.id == round_key, Round.grade_status == "running", Round.worker == worker)
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def finish(
    session: Session, round_key: int, worker: str, status: str, grades: list[OutputGrade]
) -> None:
    """Does nothing when it is already finished, so it can be repeated, or was taken over. Index: pk_rounds."""
    result = session.execute(
        update(Round)
        .where(Round.id == round_key, Round.grade_status == "running", Round.worker == worker)
        .values(grade_status=status, heartbeat_at=None)
    )
    if result.rowcount == 1:
        session.add_all(grades)


def waiting_ids(session: Session) -> list[UUID]:
    """Index: ix_rounds_grade_status_id."""
    query = select(Round.public_id).where(Round.grade_status == "queued").order_by(Round.id)
    return list(session.scalars(query))


def requeue_stale(session: Session, gone: Gone) -> list[UUID]:
    """Queue again what nobody works on any more. Index: ix_rounds_grade_status_id."""
    query = (
        update(Round)
        .where(Round.grade_status == "running", gone.matches(Round))
        .values(grade_status="queued", heartbeat_at=None)
        .returning(Round.public_id)
        .execution_options(synchronize_session=False)
    )
    return list(session.scalars(query))


def of_round_query(round_key: int) -> Select:
    """Index: uq_clips_round_id_position, uq_outputs_clip_id_label, uq_output_grades_output_id_version."""
    return (
        select(OutputGrade)
        .join(Output, OutputGrade.output_id == Output.id)
        .join(Clip, Output.clip_id == Clip.id)
        .where(Clip.round_id == round_key)
        .order_by(OutputGrade.id)
    )


def of_round(session: Session, round_key: int) -> dict[int, OutputGrade]:
    """The newest grade of each graded output, by output key."""
    return {grade.output_id: grade for grade in session.scalars(of_round_query(round_key))}


def judged_query(version: str) -> Select:
    """Every graded output of the scored rounds with the owner's marks.

    Index: ix_rounds_status_id, uq_clips_round_id_position, uq_outputs_clip_id_label,
    uq_output_grades_output_id_version.
    """
    return (
        select(
            Round.source_kind,
            Round.held_out,
            Clip.id.label("clip"),
            Clip.root,
            Clip.path,
            Output.engine,
            Output.rank,
            Output.severe,
            OutputGrade.grade,
            OutputGrade.flags,
            OutputGrade.metrics,
        )
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .join(OutputGrade, OutputGrade.output_id == Output.id)
        .where(Round.status == "scored", OutputGrade.version == version)
        .order_by(Round.id.desc())
        .limit(MAX_JUDGED)
    )


def judged(session: Session, version: str) -> list:
    return list(session.execute(judged_query(version)))


def graded_query(version: str) -> Select:
    """Grades and flags only, of the same outputs as judged_query and by the same indexes: the
    measurements are most of a row and the results do not show them."""
    return judged_query(version).with_only_columns(
        Round.source_kind, Output.engine, OutputGrade.grade, OutputGrade.flags
    )


def graded(session: Session, version: str) -> list:
    return list(session.execute(graded_query(version)))
