"""Queries on the presets that people saved."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Preset


def add(session: Session, preset: Preset) -> None:
    session.add(preset)


def listing(session: Session, limit: int, media: str = "video") -> list[Preset]:
    """Index: uq_presets_name."""
    query = select(Preset).where(Preset.media == media)
    return list(session.scalars(query.order_by(Preset.name).limit(limit)))


def get(
    session: Session, public_id: UUID, *, lock: bool = False, media: str = "video"
) -> Preset | None:
    """Index: uq_presets_public_id."""
    query = select(Preset).where(Preset.public_id == public_id, Preset.media == media)
    return session.scalar(query.with_for_update() if lock else query)


def remove(session: Session, preset: Preset) -> None:
    """Index: pk_presets."""
    session.delete(preset)
    session.flush()
