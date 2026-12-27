"""Queries on AI grades. Callers read them for scored rounds only."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.models import Clip, Output, OutputGrade, Round

# Newest outputs first; far more than one person will judge.
MAX_JUDGED = 20_000


def claim(session: Session, public_id: UUID) -> bool:
    """Compare-and-set, so a task delivered twice grades once. Index: uq_rounds_public_id."""
    result = session.execute(
        update(Round)
        .where(Round.public_id == public_id, Round.grade_status == "queued")
        .values(grade_status="running")
    )
    return result.rowcount == 1


def finish(session: Session, round_key: int, status: str, grades: list[OutputGrade]) -> None:
    """Index: pk_rounds."""
    session.add_all(grades)
    session.execute(update(Round).where(Round.id == round_key).values(grade_status=status))


def waiting_ids(session: Session) -> list[UUID]:
    """Index: ix_rounds_grade_status_id."""
    query = select(Round.public_id).where(Round.grade_status == "queued").order_by(Round.id)
    return list(session.scalars(query))


def requeue_running(session: Session) -> None:
    """Index: ix_rounds_grade_status_id."""
    session.execute(
        update(Round).where(Round.grade_status == "running").values(grade_status="queued")
    )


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
