"""Queries on profiles, background task runs and the GPU worker's report."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import Preferences, Profile, Round, TaskRun, WorkerState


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


def save_profile(session: Session, source_kind: str, engine: str, round_key: int | None) -> None:
    """One statement, so two first saves at once both succeed. Index: uq_profiles_source_kind."""
    chosen = {"engine": engine, "round_id": round_key}
    dialect = sqlite if session.get_bind().dialect.name == "sqlite" else postgresql
    query = dialect.insert(Profile).values(source_kind=source_kind, **chosen)
    session.execute(query.on_conflict_do_update(index_elements=[Profile.source_kind], set_=chosen))


def task_run(session: Session, kind: str, *, lock: bool = False) -> TaskRun | None:
    """Index: uq_task_runs_kind."""
    query = select(TaskRun).where(TaskRun.kind == kind)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def add_task_run(session: Session, run: TaskRun) -> None:
    session.add(run)


def claim_task(session: Session, kind: str, now: datetime) -> bool:
    """Index: uq_task_runs_kind."""
    result = session.execute(
        update(TaskRun)
        .where(TaskRun.kind == kind, TaskRun.status == "queued")
        .values(status="running", heartbeat_at=now)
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


def fail_stale_task(session: Session, kind: str, stale_before: datetime, log: str) -> None:
    """Index: uq_task_runs_kind."""
    session.execute(
        update(TaskRun)
        .where(
            TaskRun.kind == kind,
            TaskRun.status == "running",
            or_(TaskRun.heartbeat_at.is_(None), TaskRun.heartbeat_at < stale_before),
        )
        .values(status="failed", log=log, heartbeat_at=None)
    )


def worker(session: Session, name: str) -> WorkerState | None:
    """Index: uq_worker_state_name."""
    return session.scalar(select(WorkerState).where(WorkerState.name == name))


def save_worker(session: Session, name: str, gpus: list, seen_at: datetime) -> None:
    row = worker(session, name)
    if row is None:
        row = WorkerState(name=name)
        session.add(row)
    row.gpus = gpus
    row.seen_at = seen_at


def save_encoders(session: Session, name: str, encoders: list) -> None:
    """Index: uq_worker_state_name."""
    session.execute(update(WorkerState).where(WorkerState.name == name).values(encoders=encoders))
