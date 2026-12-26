"""Queries on profiles, background task runs and the GPU worker's report."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Profile, Round, TaskRun, WorkerState


def profiles(session: Session) -> list:
    """(source kind, engine, round public id). At most one row per source kind."""
    query = (
        select(Profile.source_kind, Profile.engine, Round.public_id)
        .outerjoin(Round, Profile.round_id == Round.id)
        .order_by(Profile.source_kind)
    )
    return list(session.execute(query))


def save_profile(session: Session, source_kind: str, engine: str, round_key: int | None) -> None:
    """Index: uq_profiles_source_kind."""
    row = session.scalar(
        select(Profile).where(Profile.source_kind == source_kind).with_for_update()
    )
    if row is None:
        row = Profile(source_kind=source_kind)
        session.add(row)
    row.engine = engine
    row.round_id = round_key


def task_run(session: Session, kind: str, *, lock: bool = False) -> TaskRun | None:
    """Index: uq_task_runs_kind."""
    query = select(TaskRun).where(TaskRun.kind == kind)
    if lock:
        query = query.with_for_update()
    return session.scalar(query.execution_options(populate_existing=True))


def add_task_run(session: Session, run: TaskRun) -> None:
    session.add(run)


def claim_task(session: Session, kind: str) -> bool:
    result = session.execute(
        update(TaskRun)
        .where(TaskRun.kind == kind, TaskRun.status == "queued")
        .values(status="running")
    )
    return result.rowcount == 1


def update_task(session: Session, kind: str, **values: str) -> None:
    session.execute(update(TaskRun).where(TaskRun.kind == kind).values(**values))


def fail_live_task(session: Session, kind: str, log: str) -> None:
    session.execute(
        update(TaskRun)
        .where(TaskRun.kind == kind, TaskRun.status.in_(("queued", "running")))
        .values(status="failed", log=log)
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
