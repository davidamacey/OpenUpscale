"""What people set in the app. The machine's own settings are in .env (config.py)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import Preferences
from app.repositories import state
from app.services import presets, queue
from app.services.dispatch import Dispatcher
from app.services.errors import NotFound


def _default_preset(session: Session, settings: Settings, row: Preferences) -> str | None:
    """None also when it has been deleted since."""
    if row.default_preset is None:
        return None
    try:
        return presets.get(session, settings, row.default_preset).id
    except NotFound:
        return None


def get(session: Session, settings: Settings) -> schemas.Preferences:
    row = state.preferences(session)
    return schemas.Preferences(
        default_preset=_default_preset(session, settings, row),
        min_free_disk_gb=row.min_free_disk_gb,
        min_free_gpu_mb=row.min_free_gpu_mb,
    )


def save(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.Preferences
) -> schemas.Preferences:
    if request.default_preset:
        presets.get(session, settings, request.default_preset)
    row = state.preferences(session, lock=True)
    for name, value in request.model_dump().items():
        setattr(row, name, value)
    session.commit()
    # A lower limit may let a waiting video start.
    queue.wake(session, dispatcher)
    return get(session, settings)
