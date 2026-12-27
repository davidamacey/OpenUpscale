"""Preferences."""

from __future__ import annotations

from fastapi import APIRouter

from app import schemas
from app.api.deps import Config, Db, Queue
from app.services import preferences

router = APIRouter(prefix="/preferences", tags=["preferences"])


@router.get("")
def get_preferences(db: Db, settings: Config) -> schemas.Preferences:
    return preferences.get(db, settings)


@router.put("")
def save_preferences(
    request: schemas.Preferences, db: Db, settings: Config, queue: Queue
) -> schemas.Preferences:
    return preferences.save(db, settings, queue, request)
