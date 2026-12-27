"""Which running work nobody does any more.

Whoever claims a row writes its name in `worker`. A worker does one thing at a time, so a running row with its name
is the one it claimed; with another name, it was taken over. Every later statement about the work asks for the name.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, or_

from app.models import Shared


@dataclass(frozen=True)
class Gone:
    """As one worker sees it: its own work without a heartbeat since own_before, and that of the others only when
    their lease has run out."""

    worker: str
    own_before: datetime
    others_before: datetime

    def matches(self, row: type[Shared]) -> ColumnElement[bool]:
        own = or_(row.worker.is_(None), row.worker == self.worker)
        return or_(
            row.heartbeat_at.is_(None),
            and_(own, row.heartbeat_at < self.own_before),
            row.heartbeat_at < self.others_before,
        )
