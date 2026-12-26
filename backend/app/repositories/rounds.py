"""Queries on rounds, clips and outputs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, case, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import Clip, Output, Round

_TREE = selectinload(Round.clips).selectinload(Clip.outputs)


def add(session: Session, round_: Round) -> None:
    session.add(round_)


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Round | None:
    """Index: uq_rounds_public_id, then uq_clips_round_id_position and uq_outputs_clip_id_label."""
    query = select(Round).where(Round.public_id == public_id).options(_TREE)
    if lock:
        query = query.with_for_update()
    return session.scalar(query)


def page_query(cursor: UUID | None, limit: int) -> Select:
    """Index: pk_rounds (newest first), uq_rounds_public_id for the cursor."""
    query = select(
        Round.public_id,
        Round.name,
        Round.source_kind,
        Round.held_out,
        Round.status,
        Round.created_at,
    )
    if cursor:
        query = query.where(
            Round.id < select(Round.id).where(Round.public_id == cursor).scalar_subquery()
        )
    return query.order_by(Round.id.desc()).limit(limit)


def page(session: Session, cursor: UUID | None, limit: int) -> list:
    return list(session.execute(page_query(cursor, limit)))


def key_of(session: Session, public_id: UUID) -> tuple[int, str, str] | None:
    """(key, status, source kind). Index: uq_rounds_public_id."""
    row = session.execute(
        select(Round.id, Round.status, Round.source_kind).where(Round.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def rendering_ids(session: Session) -> list[UUID]:
    """Index: ix_rounds_status_id."""
    query = select(Round.public_id).where(Round.status == "rendering").order_by(Round.id)
    return list(session.scalars(query))


def output_for_video(session: Session, public_id: UUID) -> tuple | None:
    """(round public id, round status, output status). Index: uq_outputs_public_id."""
    row = session.execute(
        select(Round.public_id, Round.status, Output.status)
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .where(Output.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def claim_output(session: Session, output_id: int) -> bool:
    """Compare-and-set, so a task delivered twice renders once. Index: pk_outputs."""
    result = session.execute(
        update(Output)
        .where(Output.id == output_id, Output.status == "queued")
        .values(status="running")
    )
    return result.rowcount == 1


def set_frame_rate(session: Session, clip_id: int, frame_rate: float) -> None:
    """Index: pk_clips."""
    session.execute(update(Clip).where(Clip.id == clip_id).values(frame_rate=frame_rate))


def set_output_status(session: Session, output_id: int, status: str) -> None:
    session.execute(update(Output).where(Output.id == output_id).values(status=status))


def requeue_running_outputs(session: Session) -> None:
    """Only rendering rounds have running outputs. Index: ix_rounds_status_id, then the unique keys."""
    rendering = (
        select(Clip.id).join(Round, Clip.round_id == Round.id).where(Round.status == "rendering")
    )
    session.execute(
        update(Output)
        .where(Output.clip_id.in_(rendering), Output.status == "running")
        .values(status="queued")
        .execution_options(synchronize_session=False)
    )


def results_query() -> Select:
    """One row per source kind and engine over scored rounds. A win is the best rank, not shared.

    Index: ix_rounds_status_id, uq_clips_round_id_position, uq_outputs_clip_id_label.
    """
    ranked = (
        select(
            Round.source_kind.label("source_kind"),
            Round.held_out.label("held_out"),
            Output.engine.label("engine"),
            Output.rank.label("rank"),
            Output.severe.label("severe"),
            func.min(Output.rank).over(partition_by=Output.clip_id).label("best"),
            func.count().over(partition_by=(Output.clip_id, Output.rank)).label("tied"),
        )
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .where(Round.status == "scored")
        .subquery()
    )
    won = (ranked.c.rank == ranked.c.best) & (ranked.c.tied == 1)
    return (
        select(
            ranked.c.source_kind,
            ranked.c.engine,
            func.count().label("clips"),
            func.sum(case((won, 1), else_=0)).label("wins"),
            func.sum(case((ranked.c.held_out, 1), else_=0)).label("held_out_clips"),
            func.sum(case((won & ranked.c.held_out, 1), else_=0)).label("held_out_wins"),
            func.sum(case((ranked.c.severe, 1), else_=0)).label("severe"),
        )
        .group_by(ranked.c.source_kind, ranked.c.engine)
        .order_by(ranked.c.source_kind, ranked.c.engine)
    )


def results(session: Session) -> list:
    return list(session.execute(results_query()))
