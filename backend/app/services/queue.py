"""The queue as a whole: its order comes from the database, and a message only wakes the worker of a card.

One wake-up runs one job. Whatever else waits for a card goes first: previews, rounds, grades, originals and the smoke
test each have a message of their own, and wake the queue when they are through.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Collection
from datetime import timedelta

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.repositories import grades, previews, rounds, state
from app.repositories import jobs as repo
from app.schemas_photo_values import Media
from app.services import cards, media, photo_estimates
from app.services.dispatch import Dispatcher
from app.services.errors import Unavailable

LOG = logging.getLogger("openupscale.queue")
PAUSED = "the queue is paused"
# Finished jobs that say how long a waiting one will take.
RECENT = 200


def free_disk_gb(settings: Settings) -> float:
    return round(shutil.disk_usage(settings.output_dir).free / 1e9, 1)


def _media_away(session: Session, settings: Settings, medium: Media | None) -> str | None:
    """A share that is gone looks like an empty folder; its jobs would fail one after the other."""
    wanted = {root for its, root in repo.waiting_media(session) if medium in (None, its)}
    away = [name for name in wanted if media.is_empty(settings.media_root(name))]
    if not away:
        return None
    return (
        f"waiting for the media folder {', '.join(sorted(away))}: it is empty or cannot be read. "
        "If the share is mounted, restart the app"
    )


def blocked(session: Session, settings: Settings, medium: Media | None = None) -> str | None:
    """Why no job of this medium starts on any card, for people; None: of either."""
    wanted = state.preferences(session)
    if wanted.queue_paused:
        return PAUSED
    if away := _media_away(session, settings, medium):
        return away
    free = free_disk_gb(settings)
    if free < wanted.min_free_disk_gb:
        return (
            f"waiting for space: {free:g} GB are free in the output folder, "
            f"and {wanted.min_free_disk_gb} GB are to stay free"
        )
    return None


def hold(session: Session, settings: Settings) -> str | None:
    """The same, or what is wrong with every card; None when the next job can start."""
    return blocked(session, settings) or cards.hold(session)


def goes_first(session: Session, without: Collection[str] = ()) -> bool:
    """Something of a video with a message of its own waits for a card, and needs none of these models."""
    smoke = state.task_run(session, "smoke")
    return bool(
        previews.waiting_ids(session, without)
        or rounds.any_waiting(session, without)
        or rounds.waiting_originals(session)
        or grades.waiting_ids(session)
        or (smoke and smoke.status == "queued")
    )


def wake(session: Session, dispatcher: Dispatcher) -> None:
    """For the videos: the photos have a lane that looks by itself (worker/photos.py). Every card at once: each takes
    another job, and one that can take none does nothing. Without a broker the workers' sweeps do this a little
    later."""
    if not repo.any_waiting(session, "video"):
        return
    try:
        for card in cards.listing(session):
            wake_card(dispatcher, card.index)
    except Unavailable:
        LOG.warning("the queue could not be woken; the worker's next sweep will")


def wake_card(dispatcher: Dispatcher, card: int) -> None:
    if dispatcher.is_empty(cards.worker_name(card)):
        dispatcher.next_job(card)


def _time_left(session: Session) -> int | None:
    """Of everything that waits. Videos and photos run beside each other."""
    videos, waiting = _videos_left(session), photo_estimates.waiting_s(session)
    if videos is None or waiting is None:
        return None
    working = sum(cards.is_open(card) for card in cards.listing(session))
    return round(max(videos, waiting) / max(1, working))


def _videos_left(session: Session) -> float | None:
    """On one card, from finished ones with the same model and height; unknown if one has none."""
    times: dict[tuple[str, int], list[timedelta]] = {}
    for engine, height, started, finished in repo.recent_times(session, RECENT):
        times.setdefault((engine, height), []).append(finished - started)
    total = timedelta()
    for engine, height, number in repo.waiting_by_recipe(session):
        known = times.get((engine, height))
        if not known:
            return None
        total += number * sum(known, timedelta()) / len(known)
    return total.total_seconds()


def report(session: Session, settings: Settings) -> schemas.Queue:
    waiting = repo.waiting(session)
    return schemas.Queue(
        paused=state.preferences(session).queue_paused,
        hold=hold(session, settings),
        waiting=waiting,
        waiting_s=_time_left(session) if waiting else None,
        free_disk_gb=free_disk_gb(settings),
    )


def pause(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.QueueRequest
) -> schemas.Queue:
    state.preferences(session, lock=True).queue_paused = request.paused
    session.commit()
    if not request.paused:
        wake(session, dispatcher)
    return report(session, settings)
