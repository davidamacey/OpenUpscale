"""Whether this worker's card takes work now: it is switched on, and enough of its memory is free. The cards are
shared with other programs, so a full one is waited for.

A worker whose card takes nothing stops taking messages, which another card then gets, and starts again when that
has changed. https://docs.celeryq.dev/en/stable/userguide/workers.html#queues
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from celery import Celery

from app.services.dispatch import GPU_QUEUE
from app.worker import heartbeat
from app.worker.context import Context

LOG = logging.getLogger("openupscale.admission")
_working = threading.Event()


@contextmanager
def admitted(context: Context) -> Iterator[bool]:
    """Around all work on the card. When refused, the work stays in the database, and the next sweep of any worker
    sends it again (recover.py)."""
    hold = heartbeat.beat(context, starting=True)
    if hold:
        LOG.warning("%s", hold)
        yield False
        return
    _working.set()
    try:
        yield True
    finally:
        _working.clear()


def take_messages(app: Celery, context: Context, hostname: str, wanted: bool) -> None:
    """Said again at every heartbeat: after a lost connection Celery forgets a queue that was added back."""
    say = app.control.add_consumer if wanted else app.control.cancel_consumer
    for queue in (GPU_QUEUE, context.worker):
        say(queue, destination=[hostname])


def look(app: Celery, context: Context, hostname: str) -> None:
    hold = heartbeat.beat(context, busy=_working.is_set())
    take_messages(app, context, hostname, wanted=hold is None)
