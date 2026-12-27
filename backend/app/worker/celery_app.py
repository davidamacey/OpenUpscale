"""Celery settings, shared by the API (which only sends) and the workers."""

from __future__ import annotations

from celery import Celery

from app.services.dispatch import TASK_QUEUES


def make_celery(broker_url: str) -> Celery:
    app = Celery("openupscale", broker=broker_url)
    app.conf.update(
        task_routes={name: {"queue": queue} for name, queue in TASK_QUEUES.items()},
        task_ignore_result=True,
        # Acknowledge on start: hours-long tasks would otherwise be redelivered while running.
        # A killed worker's work is found in the database and queued again (recover.py).
        task_acks_late=False,
        worker_prefetch_multiplier=1,
        # A busy worker leaves the next message in the queue, for a card that is free.
        # https://docs.celeryq.dev/en/stable/userguide/optimizing.html#disable-prefetch
        worker_disable_prefetch=True,
        broker_connection_retry_on_startup=True,
        broker_connection_timeout=5,
        broker_transport_options={"socket_timeout": 10, "socket_connect_timeout": 5},
    )
    return app
