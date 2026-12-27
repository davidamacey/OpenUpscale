"""What every worker function needs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings


def _never() -> bool:
    return False


@dataclass(frozen=True)
class Context:
    settings: Settings
    sessions: sessionmaker[Session]
    # Asked while a command runs: true ends it.
    should_stop: Callable[[], bool] = _never
