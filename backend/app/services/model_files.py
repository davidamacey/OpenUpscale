"""Ask for a model to be downloaded, checked or removed. The downloader, the only one that may write the model
store, does it (worker/model_files.py)."""

from __future__ import annotations

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import ModelFile
from app.repositories import jobs, previews, rounds
from app.repositories import model_files as repo
from app.services import engines, own_models, presets, weights
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Invalid, NotFound, Unavailable

LOG = logging.getLogger("openupscale.model_files")


def in_use(session: Session, engine: str) -> str | None:
    """Why the model has to stay, or None. For every model alike while a blind round is rendered: an answer for
    one model would tell what is in the round."""
    if rounds.any_rendering(session):
        return "a blind round is being rendered: no model can be removed until it is done"
    clean = next((step for step, model in engines.CLEANERS.items() if model == engine), None)
    if medium := jobs.medium_with(session, engine, clean):
        return f"a {medium} in the queue needs it"
    if previews.any_live_with(session, engine, clean):
        return "a preview needs it"
    return None


def _described(settings: Settings, engine_id: str) -> engines.Described:
    if engine_id in own_models.listing(settings):
        raise Invalid("this is your own model: its files are in own/ in the model store")
    engine = engines.catalogue().get(engine_id)
    if engine is None:
        raise NotFound(f"unknown engine: {engine_id}")
    if not engine.weights:
        raise Invalid(f"{engine.name} is built in: it has no file")
    return engine


def _ask(session: Session, name: str, task: str) -> None:
    """Asking twice starts it once."""
    row = repo.get(session, name, lock=True)
    if row is None:
        row = ModelFile(name=name, managed=False)
        repo.add(session, row)
    elif row.status in repo.BUSY:
        if row.task != task:
            raise Conflict("something else is being done with this model: try again in a moment")
        return
    row.status, row.task, row.bytes_done, row.note = "queued", task, 0, None


def _needed_elsewhere(settings: Settings, engine: engines.Described) -> set[str]:
    """Its files that another model uses too, one that has a file of its own in the store."""
    files, needed = weights.manifest(settings), set()
    for other in engines.catalogue().values():
        shared = set(other.weights) & set(engine.weights)
        own = set(other.weights) - shared
        if other.id == engine.id or not shared:
            continue
        if any(weights.on_disk(settings, files[name]) for name in own):
            needed |= shared
    return needed


def _start(session: Session, dispatcher: Dispatcher) -> None:
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("that was asked for at the same moment, try again") from error
    try:
        dispatcher.model_files()
    except Unavailable:
        LOG.warning("the downloader could not be called; its next sweep finds the work")


def _card(session: Session, settings: Settings, engine_id: str) -> schemas.Engine:
    return next(e for e in engines.listing(session, settings) if e.id == engine_id)


def download(
    session: Session, settings: Settings, dispatcher: Dispatcher, engine_id: str
) -> schemas.Engine:
    engine = _described(settings, engine_id)
    card = _card(session, settings, engine_id)
    if card.state == "unavailable":
        raise Conflict(f"{engine.name} cannot run here: {card.note}")
    if card.state != "ready":
        files, rows = weights.manifest(settings), repo.listing(session)
        for name in engine.weights:
            if weights.state(settings, files[name], rows.get(name)) != "ready":
                _ask(session, name, "download")
        _start(session, dispatcher)
    return _card(session, settings, engine_id)


def download_suggested(
    session: Session, settings: Settings, dispatcher: Dispatcher
) -> list[schemas.Engine]:
    """The models that the presets start with, those for photos, and what the AI grade needs."""
    used = (engines.catalogue()[row.engine] for row in presets.built_in().values())
    suggested = {name for engine in used for name in engine.weights}
    rows = repo.listing(session)
    for item in weights.in_groups(settings, *weights.wanted_groups(settings)):
        wanted = item.group != weights.CORE or item.name in suggested
        row = rows.get(item.name)
        busy = row is not None and row.status in repo.BUSY
        if wanted and not busy and weights.state(settings, item, row) != "ready":
            _ask(session, item.name, "download")
    _start(session, dispatcher)
    return engines.listing(session, settings)


def verify(
    session: Session, settings: Settings, dispatcher: Dispatcher, engine_id: str
) -> schemas.Engine:
    engine = _described(settings, engine_id)
    if _card(session, settings, engine_id).state in ("missing", "failed"):
        raise Conflict(f"{engine.name} is not downloaded")
    for name in engine.weights:
        _ask(session, name, "check")
    _start(session, dispatcher)
    return _card(session, settings, engine_id)


def remove(
    session: Session, settings: Settings, dispatcher: Dispatcher, engine_id: str
) -> schemas.Engine:
    engine = _described(settings, engine_id)
    card = _card(session, settings, engine_id)
    if card.state not in ("ready", "damaged"):
        raise Conflict(f"there is no file of {engine.name} to remove now")
    if not card.removable:
        raise Conflict(
            f"the file of {engine.name} was not downloaded by this app, and another may use it"
        )
    if why := in_use(session, engine_id):
        raise Conflict(why)
    rows, kept = repo.listing(session), _needed_elsewhere(settings, engine)
    for name in engine.weights:
        if name in rows and rows[name].managed and name not in kept:
            _ask(session, name, "remove")
    _start(session, dispatcher)
    return _card(session, settings, engine_id)
