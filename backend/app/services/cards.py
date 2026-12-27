"""The graphics cards: one worker each, which takes work only while its card is on and has memory free."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app import schemas
from app.models import WorkerState, utcnow
from app.repositories import state
from app.services.errors import Invalid, NotFound
from app.services.wire import aware

ONLINE_WITHIN = timedelta(seconds=60)
# One that was taken out of .env is forgotten after that; until then it is shown as not running.
KNOWN_FOR = timedelta(days=7)
UNKNOWN = {"uuid": None, "name": "Graphics card", "memory_used_mb": 0, "memory_total_mb": 0}


def worker_name(card: int) -> str:
    """Of the card's worker, and of the queue that only this worker takes from."""
    return f"gpu{card}"


def card_of(worker: str | None) -> int | None:
    number = (worker or "").removeprefix("gpu")
    return int(number) if number.isdecimal() else None


def record(
    session: Session, card: int, gpu: dict | None, *, busy: bool, starting: bool = False
) -> str | None:
    """Stores what the card says of itself, and gives the reason why it takes nothing now. The memory of a busy card
    is not looked at: its own work uses it."""
    needed = state.preferences(session).min_free_gpu_mb
    row = state.save_worker(session, worker_name(card), card, gpu, utcnow())
    row.hold = None if busy else _hold(row, gpu, needed)
    row.busy = busy or (starting and row.hold is None)
    return row.hold


def _hold(row: WorkerState, gpu: dict | None, needed_mb: int) -> str | None:
    if not row.enabled:
        return f"card {row.card} is switched off"
    if gpu is None:
        return f"card {row.card} does not answer"
    free = gpu["memory_total_mb"] - gpu["memory_used_mb"]
    if free >= needed_mb:
        return None
    return (
        f"waiting for memory on card {row.card}: {free / 1024:.1f} GB are free, "
        f"and work starts from {needed_mb / 1024:g} GB"
    )


def encodes(row: WorkerState) -> list[str]:
    """The codecs that the card itself encodes, without the processor."""
    found = (
        e["codec"] for e in row.encoders or [] if e["works"] and e["encoder"].endswith("_nvenc")
    )
    return list(dict.fromkeys(found))


def _wire(row: WorkerState) -> schemas.Gpu:
    return schemas.Gpu(
        index=row.card,
        **(row.gpu or UNKNOWN),
        online=utcnow() - aware(row.seen_at) < ONLINE_WITHIN,
        enabled=row.enabled,
        busy=row.busy,
        # Known here before the worker has looked again.
        hold=row.hold if row.enabled else f"card {row.card} is switched off",
        encodes=encodes(row),
    )


def listing(session: Session) -> list[schemas.Gpu]:
    since = utcnow() - KNOWN_FOR
    return [_wire(row) for row in state.workers(session) if aware(row.seen_at) > since]


def is_open(card: schemas.Gpu) -> bool:
    """It takes work, now or after what it does."""
    return card.online and card.hold is None


def hold(session: Session) -> str | None:
    """Why no card takes anything; None when one does, or none is known."""
    online = [card for card in listing(session) if card.online]
    if any(is_open(card) for card in online):
        return None
    return "; ".join(card.hold for card in online if card.hold) or None


def any_idle(session: Session) -> bool:
    return any(is_open(card) and not card.busy for card in listing(session))


def waits_for(card: int, known: list[schemas.Gpu]) -> str | None:
    """What keeps a job that only this card may take."""
    found = next((gpu for gpu in known if gpu.index == card), None)
    if found is None or not found.online:
        return f"card {card} is not running: start it, or cancel this and queue it for any card"
    return found.hold


def require(session: Session, card: int) -> None:
    if card not in {gpu.index for gpu in listing(session)}:
        raise Invalid(f"there is no card {card}")


def switch(session: Session, card: int, enabled: bool) -> schemas.Gpu:
    row = state.worker(session, worker_name(card), lock=True)
    if row is None:
        raise NotFound(f"there is no card {card}")
    row.enabled = enabled
    if enabled:
        # Its worker looks at the memory again before it takes anything.
        row.hold = None
    session.commit()
    return _wire(row)
