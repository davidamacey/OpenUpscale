"""Which videos a request for jobs means: one, a folder, a season or a show, and which of them still need it."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import batched

from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.repositories import jobs, library
from app.services import media
from app.services.errors import Invalid, ServiceError
from app.services.placing import LOOKED_UP_AT_ONCE


@dataclass(frozen=True)
class Place:
    """A video or a folder, or the season or show of a video; whether to make another file beside one that is
    finished, the only card that may, and whether to leave out the videos that do not need it."""

    root: str
    path: str
    keep_both: bool
    card: int | None = None
    scope: schemas.Scope = "path"
    needed_only: bool = False


@dataclass
class Selection:
    label: str
    paths: list[str]
    # Those with a name that is not valid UTF-8.
    skipped: int = 0
    # Left out: in the queue, with an upscale, or HD already.
    already: int = 0
    finished: int = 0
    hd: int = 0
    # Still in paths, though nobody knows yet whether they are HD.
    unmeasured: int = 0


def select(session: Session, settings: Settings, place: Place) -> Selection:
    found = _asked(session, settings, place)
    return _needed(session, place.root, found) if place.needed_only else found


def _asked(session: Session, settings: Settings, place: Place) -> Selection:
    if place.scope == "path":
        paths, skipped = media.videos_in(settings, place.root, place.path)
        inside = "" if place.path in ("", ".") else f"/{place.path.strip('/')}"
        return Selection(f"{place.root}{inside}", paths, skipped)
    known = library.show_of(session, place.root, place.path)
    if known is None or known.show is None:
        raise Invalid("it is not known which show this video belongs to")
    season = known.season if place.scope == "season" else None
    if place.scope == "season" and season is None:
        raise Invalid("it is not known which season this video belongs to")
    limit = media.MAX_FOLDER_JOBS
    paths = library.videos_of(session, place.root, known.show, season, limit + 1)
    if len(paths) > limit:
        raise Invalid(f"more than {limit} videos: choose a season")
    label = known.show if season is None else f"{known.show}, season {season}"
    return Selection(label, [path for path in paths if _is_there(settings, place.root, path)])


def _is_there(settings: Settings, root: str, path: str) -> bool:
    """The index can be an hour old."""
    try:
        media.resolve_video(settings, root, path)
    except ServiceError:
        return False
    return True


def _needed(session: Session, root: str, found: Selection) -> Selection:
    left = Selection(found.label, [], found.skipped)
    for some in batched(found.paths, LOOKED_UP_AT_ONCE):
        paths = list(some)
        live = jobs.live_paths(session, root, paths)
        states = {row.path: row for row in library.states(session, root, paths)}
        for path in paths:
            state = states.get(path)
            if path in live:
                left.already += 1
            elif state and state.upscaled:
                left.finished += 1
            elif state and state.height and state.height > library.SD_LINES:
                left.hd += 1
            else:
                left.unmeasured += not (state and state.height)
                left.paths.append(path)
    return left
