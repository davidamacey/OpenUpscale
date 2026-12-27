"""Work that outlives a short database outage, and that is found again when its worker does not.

Whoever works on a row renews its heartbeat. When that stops, the sweep (recover.py) queues the row again.
"""

from __future__ import annotations

import fcntl
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from kombu.utils.functional import retry_over_time
from sqlalchemy.orm import Session

from app.db import AWAY
from app.models import utcnow
from app.worker.context import Context

LOG = logging.getLogger("openupscale.lease")
RENEW_EVERY_S = 1.0
EXPIRES_AFTER = timedelta(minutes=2)
MAX_PAUSE_S = 15
GIVE_UP_S = 3600


def stored[T](context: Context, work: Callable[[Session], T]) -> T:
    """One transaction that has to succeed: tried again with a growing pause while the database is away.

    The answer to a commit can be lost, so work must do no harm when it runs twice.
    https://docs.celeryq.dev/projects/kombu/en/stable/reference/kombu.utils.functional.html
    """

    def once() -> T:
        with context.sessions.begin() as session:
            return work(session)

    def log(error: Exception, pauses: Iterator[float], _retries: int) -> float:
        pause = next(pauses)
        LOG.warning("no database (%s), trying again in %g s", type(error).__name__, pause)
        return pause

    return retry_over_time(
        once,
        AWAY,
        errback=log,
        interval_start=1,
        interval_step=2,
        interval_max=MAX_PAUSE_S,
        timeout=GIVE_UP_S,
    )


def tried[T](context: Context, work: Callable[[Session], T], otherwise: T) -> T:
    """One transaction that may fail: without a database the answer is otherwise, and the work goes on."""
    try:
        with context.sessions.begin() as session:
            return work(session)
    except AWAY as error:
        LOG.warning("no database (%s), the work goes on", type(error).__name__)
        return otherwise


class Lease:
    def __init__(self, context: Context, renew: Callable[[Session, datetime], bool]) -> None:
        self._context, self._renew = context, renew
        self._asked, self._lost = 0.0, False

    def lost(self) -> bool:
        """Whether to stop: the work was cancelled. Renews the lease; no answer means go on."""
        if not self._lost and time.monotonic() - self._asked >= RENEW_EVERY_S:
            now = utcnow()
            self._lost = not tried(self._context, lambda s: self._renew(s, now), otherwise=True)
            self._asked = time.monotonic()
        return self._lost


@contextmanager
def alone_in(folder: Path) -> Iterator[bool]:
    """Whether no other worker is inside. All of them are on this machine, and the lock ends with its process."""
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(handle)


@contextmanager
def closed_on_error(close: Callable[[], None]) -> Iterator[None]:
    """Runs close when the block raises, so that work with a defect fails once and not for ever.

    Not when the database stayed away: then the lease runs out and the work is queued again.
    """
    settled = False
    try:
        yield
        settled = True
    except AWAY:
        settled = True
        raise
    finally:
        if not settled:
            close()
