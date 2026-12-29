"""The graphics cards: one worker each, which takes work only while its card is on and has memory free."""

from __future__ import annotations

import math
from datetime import timedelta

from sqlalchemy.orm import Session

from app import schemas
from app.models import WorkerState, utcnow
from app.repositories import photos as photos_repo
from app.repositories import state
from app.services import engines
from app.services.errors import Invalid, NotFound
from app.services.wire import aware

ONLINE_WITHIN = timedelta(seconds=60)
# One that was taken out of .env is forgotten after that; until then it is shown as not running.
KNOWN_FOR = timedelta(days=7)
# What the program for photos may use (runner/photo_run.py).
PHOTOS_MB = 3072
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
        # A container can lose its card while it runs, and has to be made anew:
        # https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/troubleshooting.html
        return (
            f"card {row.card} does not answer: run nvidia-smi on this machine; if it works there, "
            "`./openupscale.sh stop` and `start`"
        )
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


def _photos_held(card: schemas.Gpu, needed_mb: int) -> str | None:
    """Why this card starts no photo now. One may run beside a video, which `hold` says nothing of."""
    if not card.online:
        return f"card {card.index} is not running"
    if not card.enabled:
        return f"card {card.index} is switched off"
    free = _free_mb(card)
    if card.memory_total_mb and free >= needed_mb:
        return None
    return card.hold or (
        f"waiting for memory on card {card.index}: {free / 1024:.1f} GB are free, "
        f"and photos start from {needed_mb / 1024:g} GB"
    )


def photos_need_mb(session: Session) -> int:
    """Free memory from which a card starts photos, also beside a video."""
    return max(PHOTOS_MB, state.preferences(session).min_free_gpu_mb)


def photos_wait_for(session: Session, card: int | None = None) -> str | None:
    """What keeps the photos that this card may take; None: any. Nothing, while one is made: the next follows it."""
    if photos_repo.any_running(session):
        return None
    needed = photos_need_mb(session)
    asked = [found for found in listing(session) if card in (None, found.index)]
    held = [_photos_held(found, needed) for found in asked]
    return "; ".join(filter(None, held)) or None if all(held) else None


def require(session: Session, card: int) -> None:
    if card not in {gpu.index for gpu in listing(session)}:
        raise Invalid(f"there is no card {card}")


def _free_mb(card: schemas.Gpu) -> int:
    return card.memory_total_mb - card.memory_used_mb


def too_large(session: Session, card: int) -> list[str]:
    """The models there is no room for on this card, by its last report from before its work began."""
    return next((engines.too_large(_free_mb(c)) for c in listing(session) if c.index == card), [])


def _has_room(card: schemas.Gpu, engine: str) -> bool:
    # What fills a busy card is mostly its own work, and that ends.
    memory_mb = card.memory_total_mb if card.busy else _free_mb(card)
    return is_open(card) and engine not in engines.too_large(memory_mb)


def with_room(session: Session, engine: str) -> int | None:
    """A card that could run it now, or after what it does."""
    return next((card.index for card in listing(session) if _has_room(card, engine)), None)


def require_room(session: Session, wanted: list[str], card: int | None = None) -> None:
    """The cards that may do it are large enough, however full they are now. One that has not answered yet may be."""
    known = [c for c in listing(session) if card in (None, c.index)]
    largest = max((c.memory_total_mb or math.inf for c in known), default=math.inf)
    for name in wanted:
        if name in engines.too_large(largest):
            engine = engines.catalogue()[name]
            where = "no card here has" if card is None else f"card {card} does not have"
            raise Invalid(
                f"{engine.name} needs {engine.needs_gb} GB of graphics memory, which {where}"
            )


def waits_for_room(engine: str, known: list[schemas.Gpu]) -> str | None:
    """What keeps a job that any card may take, when none has the memory for its model now."""
    if any(_has_room(card, engine) for card in known):
        return None
    if not (needs := engines.catalogue()[engine].needs_gb if engine in engines.catalogue() else 0):
        return None
    return f"{needs} GB have to be free on a graphics card"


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
