"""Queries on the presets that people saved."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Preset


def add(session: Session, preset: Preset) -> None:
    session.add(preset)


def listing(session: Session, limit: int) -> list[Preset]:
    """Index: uq_presets_name."""
    return list(session.scalars(select(Preset).order_by(Preset.name).limit(limit)))


def get(session: Session, public_id: UUID, *, lock: bool = False) -> Preset | None:
    """Index: uq_presets_public_id."""
    query = select(Preset).where(Preset.public_id == public_id)
    return session.scalar(query.with_for_update() if lock else query)


def remove(session: Session, preset: Preset) -> None:
    """Index: pk_presets."""
    session.delete(preset)
    session.flush()
