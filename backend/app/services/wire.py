"""Small helpers shared by the serializers."""

from __future__ import annotations

from datetime import UTC, datetime

from app import schemas
from app.models import WithArea


def aware(moment: datetime) -> datetime:
    """SQLite drops the time zone; everything stored is UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def area(row: WithArea) -> schemas.Area | None:
    """None for a video."""
    if row.area_x is None:
        return None
    return schemas.Area(x=row.area_x, y=row.area_y, w=row.area_w, h=row.area_h)
