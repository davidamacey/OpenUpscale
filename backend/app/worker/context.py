"""What every worker function needs."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings


@dataclass(frozen=True)
class Context:
    settings: Settings
    sessions: sessionmaker[Session]
