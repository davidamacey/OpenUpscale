"""Queries on rounds, clips and outputs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, case, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import Clip, Output, Round
from app.repositories.text import has, words

# Rounds with videos to look at.
JUDGED = ("ready", "scored")
_TREE = selectinload(Round.clips).selectinload(Clip.outputs)


def add(session: Session, round_: Round) -> None:
    session.add(round_)


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Round | None:
    """Index: uq_rounds_public_id, then uq_clips_round_id_position and uq_outputs_clip_id_label."""
    query = select(Round).where(Round.public_id == public_id).options(_TREE)
    if lock:
        query = query.with_for_update()
    return session.scalar(query)


def page_query(
    cursor: UUID | None,
    limit: int,
    q: str = "",
    status: str | None = None,
    source_kind: str | None = None,
) -> Select:
    """Rounds with every word in their name or in the paths of their clips.

    Index: pk_rounds (newest first), uq_rounds_public_id for the cursor; ix_rounds_search_trgm for words and
    ix_rounds_status_id for a status.
    """
    query = select(
        Round.public_id,
        Round.name,
        Round.source_kind,
        Round.held_out,
        Round.status,
        Round.created_at,
    )
    query = query.where(*(has(Round.search, word) for word in words(q)))
    if status:
        query = query.where(Round.status == status)
    if source_kind:
        query = query.where(Round.source_kind == source_kind)
    if cursor:
        query = query.where(
            Round.id < select(Round.id).where(Round.public_id == cursor).scalar_subquery()
        )
    return query.order_by(Round.id.desc()).limit(limit)


def page(
    session: Session,
    cursor: UUID | None,
    limit: int,
    q: str = "",
    status: str | None = None,
    source_kind: str | None = None,
) -> list:
    return list(session.execute(page_query(cursor, limit, q, status, source_kind)))


def key_of(session: Session, public_id: UUID) -> tuple[int, str, str] | None:
    """(key, status, source kind). Index: uq_rounds_public_id."""
    row = session.execute(
        select(Round.id, Round.status, Round.source_kind).where(Round.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def any_rendering(session: Session) -> bool:
    """Being rendered or waiting for it. Index: ix_rounds_status_id."""
    query = select(Round.id).where(Round.status == "rendering").limit(1)
    return session.scalar(query) is not None


def unscored_part(session: Session, root: str, path: str, start_s: float, end_s: float) -> bool:
    """Some of this part of the video is in a round that is or will be judged blind. Index: ix_rounds_status_id,
    then uq_clips_round_id_position."""
    query = (
        select(Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(
            Round.status.in_(("rendering", "ready")),
            Clip.root == root,
            Clip.path == path,
            Clip.start_s < end_s,
            Clip.start_s + Clip.seconds > start_s,
        )
    )
    return session.scalar(query.limit(1)) is not None


def waiting_ids(session: Session) -> list[UUID]:
    """Rounds to render that nobody works on. Index: ix_rounds_status_id."""
    query = (
        select(Round.public_id)
        .where(Round.status == "rendering", Round.heartbeat_at.is_(None))
        .order_by(Round.id)
    )
    return list(session.scalars(query))


def states(session: Session, public_ids: list[UUID]) -> dict[UUID, tuple]:
    """(status, grade status, heartbeat) of those that exist. Index: uq_rounds_public_id."""
    query = select(Round.public_id, Round.status, Round.grade_status, Round.heartbeat_at).where(
        Round.public_id.in_(public_ids)
    )
    return {row[0]: tuple(row[1:]) for row in session.execute(query)}


def any_exist(session: Session) -> bool:
    """Index: pk_rounds."""
    return session.scalar(select(Round.id).order_by(Round.id).limit(1)) is not None


def claim(session: Session, public_id: UUID, now: datetime) -> bool:
    """Compare-and-set, so a round is rendered by one task at a time. Index: uq_rounds_public_id."""
    result = session.execute(
        update(Round)
        .where(
            Round.public_id == public_id,
            Round.status == "rendering",
            Round.heartbeat_at.is_(None),
        )
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def renew(session: Session, round_key: int, now: datetime) -> bool:
    """Say that the round is still being rendered. False when it was cancelled. Index: pk_rounds."""
    result = session.execute(
        update(Round)
        .where(Round.id == round_key, Round.status == "rendering", Round.heartbeat_at.is_not(None))
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def output_for_video(session: Session, public_id: UUID) -> tuple | None:
    """(round public id, round status, output status). Index: uq_outputs_public_id."""
    row = session.execute(
        select(Round.public_id, Round.status, Output.status)
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .where(Output.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def clip_for_original(session: Session, public_id: UUID) -> tuple | None:
    """(round public id, round status, original's status). Index: uq_clips_public_id."""
    row = session.execute(
        select(Round.public_id, Round.status, Clip.original_status)
        .join(Clip, Clip.round_id == Round.id)
        .where(Clip.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def waiting_originals(session: Session) -> list[UUID]:
    """Rounds to judge with an original still to be made. Index: ix_clips_original_queued."""
    waiting = select(Clip.round_id).where(Clip.original_status == "queued").distinct()
    keys = list(session.scalars(waiting))
    query = select(Round.public_id).where(Round.id.in_(keys), Round.status.in_(JUDGED))
    return list(session.scalars(query.order_by(Round.id.desc())))


def set_original(session: Session, clip_id: int, status: str) -> None:
    """Index: pk_clips."""
    session.execute(update(Clip).where(Clip.id == clip_id).values(original_status=status))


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


def close_output(session: Session, output_id: int, status: str) -> None:
    """A cancelled output stays cancelled. Index: pk_outputs."""
    session.execute(
        update(Output)
        .where(Output.id == output_id, Output.status == "running")
        .values(status=status)
    )


def set_error(session: Session, round_key: int, error: str) -> None:
    """The first reason is kept. Index: pk_rounds."""
    session.execute(
        update(Round).where(Round.id == round_key, Round.error.is_(None)).values(error=error)
    )


def fail(session: Session, round_key: int, error: str) -> None:
    """Index: pk_rounds."""
    set_error(session, round_key, error)
    session.execute(
        update(Round)
        .where(Round.id == round_key, Round.status == "rendering")
        .values(status="failed", heartbeat_at=None)
    )


def requeue_stale(session: Session, stale_before: datetime) -> list[UUID]:
    """Release the rounds that nobody works on any more, with the outputs left running in them.

    Index: ix_rounds_status_id, then uq_clips_round_id_position and uq_outputs_clip_id_label.
    """
    query = (
        update(Round)
        .where(Round.status == "rendering", Round.heartbeat_at < stale_before)
        .values(heartbeat_at=None)
        .returning(Round.public_id)
        .execution_options(synchronize_session=False)
    )
    released = list(session.scalars(query))
    # A round without a heartbeat has no running outputs, unless an older version left them.
    clips = (
        select(Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(Round.status == "rendering", Round.heartbeat_at.is_(None))
    )
    session.execute(
        update(Output)
        .where(Output.clip_id.in_(clips), Output.status == "running")
        .values(status="queued")
        .execution_options(synchronize_session=False)
    )
    return released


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
