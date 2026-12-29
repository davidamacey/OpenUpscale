"""A part of a photo with up to three settings, beside a plain resize and the original."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session

from app import schemas, schemas_photos
from app.config import Settings
from app.models import Preview, PreviewOutput
from app.repositories import previews as repo
from app.schemas_photo_values import PhotoSettings
from app.services import (
    engines,
    media,
    photo_areas,
    photo_estimates,
    photo_files,
    photo_options,
    photos,
)
from app.services.errors import Conflict, Invalid
from app.services.photos import Recipe
from photos.formats import Refused

MAX_WAITING = 10
PLAIN, PLAIN_LABEL = "lanczos", "Plain resize"


def picture_path(folder: Path, name: UUID | str = "original") -> Path:
    """The browser's picture of an output, or of the original."""
    return folder / f"{name}.webp"


def _labels(settings: Settings, session: Session, recipes: list[Recipe]) -> list[str]:
    names = {engine.id: engine.name for engine in engines.listing(session, settings)}
    found: list[str] = []
    for recipe in recipes:
        label = photo_options.in_words(names[recipe.engine], recipe.scale, recipe.settings)
        taken = sum(other.startswith(label) for other in found)
        found.append(f"{label} ({taken + 1})" if taken else label)
    return found


def create(
    session: Session, settings: Settings, request: schemas_photos.PhotoPreviewRequest
) -> Preview:
    """Stored; the lane of a card finds it by itself (worker/photos.py)."""
    recipes = [photos.recipe(session, settings, asked) for asked in request.settings]
    if len({recipe.work for recipe in recipes}) < len(recipes):
        # What is it, file type and quality alone change nothing in the picture.
        raise Invalid(
            "two of the settings give the same picture: choose another model, size or clean-up"
        )
    source = media.resolve_photo(settings, request.root, request.path)
    facts = photo_files.facts(settings, source)
    for recipe in recipes:
        try:
            photos.result_suffix(facts, recipe.scale, recipe.settings)
        except Refused as why:
            raise Invalid(f"{source.name} is not taken: {why}") from why
    scale = max(recipe.scale for recipe in recipes)
    area = request.area or photo_areas.middle(facts, scale)
    photo_areas.require_inside(area, facts)
    # One spelling of each path, so that it can be compared with those of the rounds.
    path = PurePosixPath(request.path).as_posix()
    if photo_areas.is_judged(session, settings, (request.root, path), area):
        raise Conflict(photo_areas.BLIND)
    if len(repo.waiting_ids(session, media="photo")) >= MAX_WAITING:
        raise Conflict(f"{MAX_WAITING} previews are waiting already: cancel one or wait")
    plain = Recipe(PLAIN_LABEL, PLAIN, scale, PhotoSettings())
    labels = [PLAIN_LABEL, *_labels(settings, session, recipes)]
    preview = Preview(
        root=request.root,
        path=path,
        media="photo",
        **photo_areas.columns(area),
        pixels=facts.pixels,
        status="queued",
        frame_rate=0.0,
        outputs=[
            PreviewOutput(position=position, label=label, status="queued", **recipe.fields())
            for position, (label, recipe) in enumerate(zip(labels, [plain, *recipes], strict=True))
        ],
    )
    repo.add(session, preview)
    session.commit()
    return preview


def queue(
    session: Session,
    settings: Settings,
    preview: Preview,
    output: PreviewOutput,
    request: schemas.QueuePreview,
) -> schemas_photos.QueuedPhotos:
    """The whole photo, with exactly the settings that were looked at."""
    wanted = Recipe(
        output.preset, output.engine, output.scale, PhotoSettings(**output.photo_settings)
    )
    photos.require_models(session, settings, wanted.engine, wanted.settings)
    place = schemas_photos.PhotoPath(root=preview.root, path=preview.path)
    found = photos.sort_out(
        session, settings, wanted, [place], keep_both=request.on_existing == "keep_both"
    )
    if refused := found.left_out()["refusals"]:
        raise Invalid(f"{refused[0].path} is not taken: {refused[0].reason}")
    return photos.store(session, wanted, found)


def estimates(
    rates: photo_estimates.Rates, preview: Preview, output: PreviewOutput
) -> dict[str, schemas.Range | None]:
    """For the whole photo: from earlier ones, or, for the time, from what this part took."""
    written = PhotoSettings(**output.photo_settings)
    whole = rates.time((output.engine, output.scale, written.clean), preview.pixels)
    if whole is None and output.seconds_taken is not None:
        share = preview.pixels / (preview.area_w * preview.area_h)
        whole = photo_estimates.from_part(output.seconds_taken, share)
    suffix = photos.likely_suffix(preview.path, written)
    return {
        "time_s": whole,
        "size_bytes": rates.size(output.scale, written, [(suffix, preview.pixels)]),
    }
