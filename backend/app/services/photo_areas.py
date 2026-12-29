"""The part of a photo that a preview or a round shows, and whether it may be shown beside the names of models."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.config import Settings
from app.repositories import photos as repo
from app.schemas_photo_values import Area
from app.schemas_photos import MAX_SHOWN_PIXELS
from app.services import media
from app.services.errors import Invalid
from app.services.photo_files import PhotoFacts

BLIND = (
    "this part of the photo is in a blind round that is not scored yet: choose another part, or save the "
    "scores first"
)


def middle(facts: PhotoFacts, scale: int) -> Area:
    """As large as it can be shown; a smaller photo is shown whole."""
    most = MAX_SHOWN_PIXELS // scale
    w, h = min(most, facts.width), min(most, facts.height)
    return Area(x=(facts.width - w) // 2, y=(facts.height - h) // 2, w=w, h=h)


def require_inside(area: Area, facts: PhotoFacts) -> None:
    if area.x + area.w > facts.width or area.y + area.h > facts.height:
        raise Invalid(f"the area is not inside the photo of {facts.width} x {facts.height} pixels")


def columns(area: Area) -> dict[str, int]:
    return {f"area_{side}": value for side, value in area.model_dump().items()}


def is_judged(
    session: Session, settings: Settings, photo: tuple[str, str], area: Area | None
) -> bool:
    """Some of it is in a round without scores; None: any part of the photo."""
    return any(media.same_file(settings, photo, other) for other in repo.unscored(session, area))


def any_judged(session: Session, settings: Settings, photos: Sequence[tuple[str, str]]) -> bool:
    """Whether a round without scores shows any of these photos."""
    unscored = repo.unscored(session, None) if photos else []
    return any(media.same_file(settings, one, other) for other in unscored for one in photos)
