"""Queries on profiles, background task runs and what the workers of the cards report."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import Preferences, Profile, Round, TaskRun, WorkerState
from app.repositories.lease import Gone


def ping(session: Session) -> None:
    session.execute(select(1))


def preferences(session: Session, *, lock: bool = False) -> Preferences:
    """The one row, which the migration made. Index: pk_preferences."""
    return session.get_one(Preferences, 1, with_for_update=lock or None)


def profiles(session: Session) -> list:
    """(source kind, engine, round public id). At most one row per source kind."""
    query = (
        select(Profile.source_kind, Profile.engine, Round.public_id)
        .outerjoin(Round, Profile.round_id == Round.id)
        .order_by(Profile.source_kind)
    )
    return list(session.execute(query))


def _insert(session: Session, table: type) -> postgresql.Insert | sqlite.Insert:
    """An insert that can become an update."""
    dialect = sqlite if session.get_bind().dialect.name == "sqlite" else postgresql
    return dialect.insert(table)


def save_profile(session: Session, source_kind: str, engine: str, round_key: int | None) -> None:
    """One statement, so two first saves at once both succeed. Index: uq_profiles_source_kind."""
    chosen = {"engine": engine, "round_id": round_key}
    query = _insert(session, Profile).values(source_kind=source_kind, **chosen)
    session.execute(query.on_conflict_do_update(index_elements=[Profile.source_kind], set_=chosen))


def task_run(session: Session, kind: str, *, lock: bool = False) -> TaskRun | None:
    """Index: uq_task_runs_kind."""
    query = select(TaskRun).where(TaskRun.kind == kind)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def add_task_run(session: Session, run: TaskRun) -> None:
    session.add(run)


def claim_task(session: Session, kind: str, worker: str, now: datetime) -> bool:
    """Index: uq_task_runs_kind."""
    result = session.execute(
        update(TaskRun)
        .where(TaskRun.kind == kind, TaskRun.status == "queued")
        .values(status="running", worker=worker, heartbeat_at=now)
    )
    return result.rowcount == 1


def queue_if_due(session: Session, kind: str, before: datetime) -> None:
    """For an action that repeats: queued when it never ran, or last ended before then. Index:
    uq_task_runs_kind."""
    if task_run(session, kind) is None:
        add_task_run(session, TaskRun(kind=kind, status="queued"))
        return
    session.execute(
        update(TaskRun)
        .where(
            TaskRun.kind == kind,
            TaskRun.status.in_(("done", "failed")),
            or_(TaskRun.heartbeat_at.is_(None), TaskRun.heartbeat_at < before),
        )
        .values(status="queued", log="")
    )


def update_task(session: Session, kind: str, **values: str | datetime | None) -> None:
    """Index: uq_task_runs_kind."""
    session.execute(update(TaskRun).where(TaskRun.kind == kind).values(**values))


def fail_stale_task(session: Session, kind: str, gone: Gone, log: str) -> None:
    """Index: uq_task_runs_kind."""
    session.execute(
        update(TaskRun)
        .where(TaskRun.kind == kind, TaskRun.status == "running", gone.matches(TaskRun))
        .values(status="failed", log=log, heartbeat_at=None)
    )


def workers(session: Session) -> list[WorkerState]:
    """One for each graphics card that has ever had one: a handful, so read whole."""
    query = select(WorkerState).order_by(WorkerState.card, WorkerState.id)
    return list(session.scalars(query.execution_options(populate_existing=True)))


def worker(session: Session, name: str, *, lock: bool = False) -> WorkerState | None:
    """Index: uq_worker_state_name."""
    query = select(WorkerState).where(WorkerState.name == name)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def save_worker(
    session: Session, name: str, card: int, gpu: dict | None, seen_at: datetime
) -> WorkerState:
    """The row stays locked. One statement, so the heartbeat and a task may both be the first. A card that does not
    answer keeps what it said last. Index: uq_worker_state_name."""
    seen = {"card": card, "seen_at": seen_at} | ({"gpu": gpu} if gpu else {})
    query = _insert(session, WorkerState).values(name=name, **seen)
    session.execute(query.on_conflict_do_update(index_elements=[WorkerState.name], set_=seen))
    return session.scalars(
        select(WorkerState)
        .where(WorkerState.name == name)
        .execution_options(populate_existing=True)
    ).one()


def save_encoders(session: Session, name: str, encoders: list) -> None:
    """Index: uq_worker_state_name."""
    session.execute(update(WorkerState).where(WorkerState.name == name).values(encoders=encoders))


def save_lacks(session: Session, name: str, lacks: dict[str, str]) -> None:
    """Index: uq_worker_state_name."""
    session.execute(update(WorkerState).where(WorkerState.name == name).values(lacks=lacks))
