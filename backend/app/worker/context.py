"""What every worker function needs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.services.cards import worker_name


def _never() -> bool:
    return False


@dataclass(frozen=True)
class Context:
    settings: Settings
    sessions: sessionmaker[Session]
    # Asked while a command runs: true ends it.
    should_stop: Callable[[], bool] = _never

    @property
    def card(self) -> int:
        """The graphics card of this worker, by its number on the host."""
        return self.settings.worker_gpu

    @property
    def worker(self) -> str:
        """What this worker writes on the rows it takes."""
        return worker_name(self.card)
