"""Hand work to the queues."""

from __future__ import annotations

import logging
from typing import Protocol
from uuid import UUID

from celery import Celery
from kombu.exceptions import ChannelError, OperationalError
from redis.exceptions import RedisError

from app.services.cards import worker_name
from app.services.errors import Unavailable

LOG = logging.getLogger("openupscale.dispatch")
# Any card's worker takes from this one. Each also has a queue of its own (cards.worker_name) for the jobs, whose
# order and card are in the database.
GPU_QUEUE = "gpu"
DOWNLOAD_QUEUE = "download"
TASK_QUEUES = {
    "openupscale.render_output": GPU_QUEUE,
    "openupscale.grade_round": GPU_QUEUE,
    "openupscale.make_originals": GPU_QUEUE,
    "openupscale.previews": GPU_QUEUE,
    "openupscale.smoke": GPU_QUEUE,
    "openupscale.model_files": DOWNLOAD_QUEUE,
    "openupscale.index_library": DOWNLOAD_QUEUE,
    "openupscale.scans": DOWNLOAD_QUEUE,
    "openupscale.uploads": DOWNLOAD_QUEUE,
}


class Dispatcher(Protocol):
    def render_output(self, output_id: UUID, card: int | None = None) -> None:
        """One version of one clip of a round, so that every free card makes one; or the one that has room for it."""
        ...

    def grade_round(self, round_id: UUID) -> None: ...

    def make_originals(self, round_id: UUID) -> None: ...

    def previews(self, card: int | None = None) -> None:
        """Call a worker for the previews that wait."""
        ...

    def next_job(self, card: int) -> None:
        """Wake the worker of a card for the first job it may take (services/queue.py)."""
        ...

    def smoke(self) -> None: ...

    def model_files(self) -> None:
        """Call the downloader for the model files with something to do."""
        ...

    def index_library(self) -> None: ...

    def scans(self) -> None:
        """Call the downloader, which needs no card, for the videos to be measured."""
        ...

    def uploads(self) -> None:
        """Call the downloader for the uploaded files to be checked."""
        ...

    def is_empty(self, queue: str) -> bool:
        """No task waits in the queue. One that a worker has already taken does not count."""
        ...


def _own_queue(card: int | None) -> str | None:
    return None if card is None else worker_name(card)


class CeleryDispatcher:
    def __init__(self, app: Celery) -> None:
        self.app = app

    def _send(self, name: str, *args: str, queue: str | None = None) -> None:
        try:
            self.app.send_task(
                name,
                args=args,
                queue=queue or TASK_QUEUES[name],
                retry=True,
                retry_policy={"max_retries": 2, "interval_start": 0.2, "interval_max": 1},
            )
        except OperationalError as error:
            LOG.error("could not queue %s: %s", name, error)
            raise Unavailable("the job queue is not reachable, try again") from error

    def render_output(self, output_id: UUID, card: int | None = None) -> None:
        self._send("openupscale.render_output", str(output_id), queue=_own_queue(card))

    def grade_round(self, round_id: UUID) -> None:
        self._send("openupscale.grade_round", str(round_id))

    def make_originals(self, round_id: UUID) -> None:
        self._send("openupscale.make_originals", str(round_id))

    def previews(self, card: int | None = None) -> None:
        self._send("openupscale.previews", queue=_own_queue(card))

    def next_job(self, card: int) -> None:
        self._send("openupscale.next_job", queue=worker_name(card))

    def smoke(self) -> None:
        self._send("openupscale.smoke")

    def model_files(self) -> None:
        self._send("openupscale.model_files")

    def index_library(self) -> None:
        self._send("openupscale.index_library")

    def scans(self) -> None:
        self._send("openupscale.scans")

    def uploads(self) -> None:
        self._send("openupscale.uploads")

    def is_empty(self, queue: str) -> bool:
        try:
            with self.app.connection_for_read() as connection:
                # Passive: ask, do not create. https://docs.celeryq.dev/projects/kombu/en/stable/reference/kombu.html
                found = connection.default_channel.queue_declare(queue, passive=True)
        except ChannelError:
            # Redis has no list without entries.
            return True
        except (OperationalError, RedisError) as error:
            raise Unavailable("the job queue is not reachable, try again") from error
        return found.message_count == 0
