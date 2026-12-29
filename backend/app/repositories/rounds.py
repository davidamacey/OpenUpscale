"""Queries on rounds, clips and outputs."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, case, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import Clip, Output, Round
from app.repositories.lease import Gone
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
    media: str | None = None,
) -> Select:
    """Rounds with every word in their name or in the paths of their clips.

    Index: pk_rounds (newest first), uq_rounds_public_id for the cursor; ix_rounds_search_trgm for words and
    ix_rounds_status_id for a status and ix_rounds_media_id for a medium.
    """
    query = select(
        Round.public_id,
        Round.name,
        Round.media,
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
    if media:
        query = query.where(Round.media == media)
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
    media: str | None = None,
) -> list:
    return list(session.execute(page_query(cursor, limit, q, status, source_kind, media)))


def key_of(session: Session, public_id: UUID) -> tuple[int, str, str] | None:
    """(key, status, source kind). Index: uq_rounds_public_id."""
    row = session.execute(
        select(Round.id, Round.status, Round.source_kind).where(Round.public_id == public_id)
    ).first()
    return tuple(row) if row else None


def any_rendering(session: Session, media: str | None = None) -> bool:
    """Being rendered or waiting for it. Index: ix_rounds_status_id."""
    query = select(Round.id).where(Round.status == "rendering")
    if media:
        query = query.where(Round.media == media)
    return session.scalar(query.limit(1)) is not None


def unscored_videos(session: Session, start_s: float, end_s: float) -> list[tuple[str, str]]:
    """(root, path) of the videos of which some of this part is in a round that is or will be judged blind. Index:
    ix_rounds_status_id, then uq_clips_round_id_position."""
    query = (
        select(Clip.root, Clip.path)
        .distinct()
        .join(Round, Clip.round_id == Round.id)
        .where(
            Round.status.in_(("rendering", "ready")),
            Clip.start_s < end_s,
            Clip.start_s + Clip.seconds > start_s,
        )
    )
    return [tuple(row) for row in session.execute(query)]


def _waiting() -> Select:
    """Of videos; photos have their own lane (repositories/photos.py). Index: ix_rounds_status_id, uq_clips_round_id_position, uq_outputs_clip_id_label."""
    return (
        select(Output.public_id)
        .join(Clip, Output.clip_id == Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(Round.status == "rendering", Round.media == "video", Output.status == "queued")
    )


def waiting_outputs(session: Session) -> list[UUID]:
    """Versions still to be made, clip by clip. Index: as _waiting."""
    return list(session.scalars(_waiting().order_by(Round.id, Clip.position, Output.label)))


def any_waiting(session: Session, without: Collection[str] = ()) -> bool:
    """A version still to be made, by another model than these. Index: as _waiting."""
    query = _waiting()
    if without:
        query = query.where(Output.engine.not_in(without))
    return session.scalar(query.limit(1)) is not None


def waiting_engine(session: Session, public_id: UUID) -> str | None:
    """The model of a version still to be made. Index: uq_outputs_public_id."""
    query = select(Output.engine).where(Output.public_id == public_id, Output.status == "queued")
    return session.scalar(query)


def states(session: Session, public_ids: list[UUID]) -> dict[UUID, tuple]:
    """(status, grade status, heartbeat of the grade, newest one of its outputs) of those that exist. Index:
    uq_rounds_public_id, then uq_clips_round_id_position and uq_outputs_clip_id_label."""
    newest = (
        select(func.max(Output.heartbeat_at))
        .join(Clip, Output.clip_id == Clip.id)
        .where(Clip.round_id == Round.id)
        .scalar_subquery()
    )
    query = select(
        Round.public_id, Round.status, Round.grade_status, Round.heartbeat_at, newest
    ).where(Round.public_id.in_(public_ids))
    return {row[0]: tuple(row[1:]) for row in session.execute(query)}


def any_exist(session: Session) -> bool:
    """Index: pk_rounds."""
    return session.scalar(select(Round.id).order_by(Round.id).limit(1)) is not None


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
    """Rounds of videos to judge with an original still to be made. Index: ix_clips_original_queued."""
    waiting = select(Clip.round_id).where(Clip.original_status == "queued").distinct()
    keys = list(session.scalars(waiting))
    query = select(Round.public_id).where(
        Round.id.in_(keys), Round.status.in_(JUDGED), Round.media == "video"
    )
    return list(session.scalars(query.order_by(Round.id.desc())))


def waits_for_original(session: Session, clip_id: int) -> bool:
    """Index: pk_clips."""
    return session.scalar(select(Clip.original_status).where(Clip.id == clip_id)) == "queued"


def set_original(session: Session, clip_id: int, status: str) -> None:
    """Index: pk_clips."""
    session.execute(update(Clip).where(Clip.id == clip_id).values(original_status=status))


def claim_output(session: Session, public_id: UUID, worker: str, now: datetime) -> bool:
    """Of a video. Compare-and-set, so a task delivered twice renders once. Index: uq_outputs_public_id."""
    rendering = (
        select(Clip.id)
        .join(Round, Clip.round_id == Round.id)
        .where(Clip.id == Output.clip_id, Round.status == "rendering", Round.media == "video")
    )
    result = session.execute(
        update(Output)
        .where(Output.public_id == public_id, Output.status == "queued", rendering.exists())
        .values(status="running", worker=worker, heartbeat_at=now)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def output_place(session: Session, public_id: UUID) -> tuple[Round, Clip, Output]:
    """An output with what it belongs to. Index: uq_outputs_public_id."""
    query = (
        select(Round, Clip, Output)
        .join(Clip, Clip.round_id == Round.id)
        .join(Output, Output.clip_id == Clip.id)
        .where(Output.public_id == public_id)
    )
    return tuple(session.execute(query).one())


def renew_output(session: Session, output_id: int, worker: str, now: datetime) -> bool:
    """Say that it is still being made. False when its round was cancelled or another worker took it over. Index:
    pk_outputs."""
    result = session.execute(
        update(Output)
        .where(Output.id == output_id, Output.status == "running", Output.worker == worker)
        .values(heartbeat_at=now)
    )
    return result.rowcount == 1


def set_frame_rate(session: Session, clip_id: int, frame_rate: float) -> None:
    """Index: pk_clips."""
    session.execute(update(Clip).where(Clip.id == clip_id).values(frame_rate=frame_rate))


def lock(session: Session, round_key: int) -> None:
    """Whoever closes outputs of one round goes one after the other, so the last one sees them all. Index:
    pk_rounds."""
    session.execute(select(Round.id).where(Round.id == round_key).with_for_update())


def close_output(session: Session, output_id: int, worker: str, status: str) -> bool:
    """False when it was cancelled, which it then stays, or taken over. Index: pk_outputs."""
    result = session.execute(
        update(Output)
        .where(Output.id == output_id, Output.status == "running", Output.worker == worker)
        .values(status=status, heartbeat_at=None)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def set_error(session: Session, round_key: int, error: str) -> None:
    """The first reason is kept. Index: pk_rounds."""
    session.execute(
        update(Round).where(Round.id == round_key, Round.error.is_(None)).values(error=error)
    )


def requeue_stale(session: Session, gone: Gone) -> list[UUID]:
    """Queue again the outputs that nobody works on any more, and which of them are of videos. Index: ix_rounds_status_id, then
    uq_clips_round_id_position and uq_outputs_clip_id_label."""
    clips = (
        select(Clip.id).join(Round, Clip.round_id == Round.id).where(Round.status == "rendering")
    )
    query = (
        update(Output)
        .where(Output.clip_id.in_(clips), Output.status == "running", gone.matches(Output))
        .values(status="queued", heartbeat_at=None)
        .returning(Output.public_id, Output.clip_id)
        .execution_options(synchronize_session=False)
    )
    found = {output_id: clip for output_id, clip in session.execute(query)}
    videos = select(Clip.id).where(Clip.id.in_(set(found.values())), Clip.media == "video")
    keys = set(session.scalars(videos)) if found else set()
    return [output_id for output_id, clip in found.items() if clip in keys]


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
