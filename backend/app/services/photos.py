"""Photos: look at them, and queue them. One job is one photo."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from sqlalchemy.orm import Session

from app import schemas_photos
from app.config import Settings
from app.models import Batch
from app.repositories import batches as batches_repo
from app.repositories import photos as repo
from app.schemas_photo_values import PhotoSettings
from app.services import (
    batches,
    cards,
    engines,
    gallery,
    media,
    photo_estimates,
    photo_files,
    photo_options,
    placing,
    uploads,
)
from app.services.errors import Invalid, NotFound
from app.services.photo_files import PhotoFacts
from app.services.placing import Target
from app.services.plex import PlexLibrary
from photos import formats

MAX_PHOTOS = schemas_photos.MAX_PHOTOS
# Opened for one request, beside those that are known already.
OPENED = 200
OPENED_WITHIN_S = 5.0
Source = tuple[str, str]  # media folder, path below it


@dataclass(frozen=True)
class Recipe:
    """What is made of a photo, worked out when it is asked for."""

    preset: str
    engine: str
    scale: int
    settings: PhotoSettings

    @property
    def work(self) -> photo_estimates.Work:
        return self.engine, self.scale, self.settings.clean

    def fields(self) -> dict:
        """As the rows of jobs and previews have them."""
        return {
            "preset": self.preset,
            "engine": self.engine,
            "scale": self.scale,
            "photo_settings": self.settings.model_dump(),
        }


def recipe(session: Session, settings: Settings, asked: schemas_photos.PhotoRecipe) -> Recipe:
    engine = asked.engine or photo_options.best(session, asked.kind)
    require_models(session, settings, engine, asked.settings)
    return Recipe(photo_options.KINDS[asked.kind][0], engine, asked.scale, asked.settings)


def require_models(
    session: Session, settings: Settings, engine: str, written: PhotoSettings
) -> None:
    cleaners = [engines.CLEANERS[written.clean]] if written.clean else []
    engines.require_installed(session, settings, [engine], "photo", cleaners)


def browse(
    settings: Settings, plex: PlexLibrary, root: str, path: str, cursor: str | None, limit: int
) -> schemas_photos.PhotoFolder:
    page, others = media.browse(settings, root, path, cursor, limit, media.PHOTO_LIKE_RE)
    base = media.root_dir(settings, root)
    for item in page.items:
        art = plex.folder(item.path) if item.is_dir else None
        try:
            changed = 0 if art and art.thumb else (base / item.path).stat().st_mtime_ns
        except OSError:
            continue
        item.thumb_url = gallery.thumb_url(root, item.path, art, changed)
    return schemas_photos.PhotoFolder(**dict(page), others=others)


def info(settings: Settings, root: str, path: str) -> schemas_photos.PhotoInfo:
    found = photo_files.facts(settings, media.resolve_photo(settings, root, path))
    return schemas_photos.PhotoInfo(**found.model_dump() | {"format": NAMES[found.format]})


NAMES = {
    "jpeg": "JPEG",
    "png": "PNG",
    "tiff": "TIFF",
    "webp": "WebP",
    "avif": "AVIF",
    "heic": "HEIC",
}


def result_suffix(found: PhotoFacts, scale: int, settings: PhotoSettings) -> str:
    """The extension of the result. Raises formats.Refused when none can be made."""
    output = formats.output_format(found.format, alpha=found.alpha, wanted=settings.format)
    formats.check_result(found.width, found.height, scale, output)
    return formats.SUFFIXES[output]


def likely_suffix(path: str, settings: PhotoSettings) -> str:
    """Of a photo that was not opened. The program that makes it has the last word."""
    if settings.format != "same":
        return formats.SUFFIXES[settings.format]
    suffix = PurePosixPath(path).suffix.lower()
    named = next((name for name, its in formats.EXTENSIONS.items() if suffix in its), "jpeg")
    return formats.SUFFIXES[formats.output_format(named, alpha=False)]


@dataclass
class _Chosen:
    """What a request names, once each."""

    label: str
    sources: list[Source] = field(default_factory=list)
    # Names that are not valid UTF-8.
    skipped: int = 0
    refused: dict[Source, str] = field(default_factory=dict)


@dataclass
class _Sorted:
    """What a request comes to: the new jobs, and what is left out."""

    chosen: _Chosen
    new: dict[Source, str] = field(default_factory=dict)
    facts: dict[Source, PhotoFacts] = field(default_factory=dict)
    already: int = 0
    finished: int = 0
    too_long: int = 0

    def left_out(self) -> dict:
        refused = list(self.chosen.refused.items())[: schemas_photos.MAX_REFUSALS_SHOWN]
        return {
            "already": self.already,
            "finished": self.finished,
            "skipped": self.chosen.skipped,
            "too_long": self.too_long,
            "refused": len(self.chosen.refused),
            "refusals": [
                schemas_photos.Refusal(path=f"{root}/{path}", reason=why)
                for (root, path), why in refused
            ],
        }


def _label(photos: list[schemas_photos.PhotoPath], found: int) -> str:
    if len(photos) > 1:
        return f"{found} photos"
    inside = PurePosixPath(photos[0].path).as_posix().strip("/")
    return photos[0].root if inside in ("", ".") else f"{photos[0].root}/{inside}"


def _in_folder(settings: Settings, root: str, asked: str, chosen: _Chosen) -> Iterable[str]:
    base = media.root_dir(settings, root)
    skipped: list[str] = []
    yield from media.walk(
        base, base / Path(asked), skipped=skipped.append, kind=media.PHOTO_LIKE_RE
    )
    chosen.skipped += len(skipped)


def _choose(settings: Settings, photos: list[schemas_photos.PhotoPath]) -> _Chosen:
    chosen = _Chosen("")
    seen: dict[Source, None] = {}
    for asked in photos:
        try:
            real = media.resolve(settings, asked.root, asked.path)
        except NotFound as error:
            chosen.refused[asked.root, asked.path] = str(error)
            continue
        paths = (
            _in_folder(settings, asked.root, asked.path, chosen)
            if real.is_dir()
            else [PurePosixPath(asked.path).as_posix()]
        )
        for path in paths:
            seen[asked.root, path] = None
            if len(seen) > MAX_PHOTOS:
                raise Invalid(f"more than {MAX_PHOTOS:,} photos: choose a smaller folder")
    if not seen and not chosen.refused:
        why = f": {chosen.skipped} have a name that is not valid UTF-8" if chosen.skipped else ""
        raise Invalid(f"no photos there{why}")
    for source in seen:
        try:
            _refuse_by_name(settings, source)
        except Invalid as error:
            chosen.refused[source] = str(error)
        else:
            chosen.sources.append(source)
    chosen.label = _label(photos, len(chosen.sources))
    return chosen


def _refuse_by_name(settings: Settings, source: Source) -> None:
    if why := formats.refused_by_name(PurePosixPath(source[1]).suffix):
        raise Invalid(why)
    if not media.PHOTO_RE.search(source[1]):
        raise Invalid("it is not a photo")
    # Also what a link leads to.
    media.resolve_photo(settings, *source)


def _targets(settings: Settings, wanted: Recipe, sources: Iterable[Source]) -> dict[Source, Target]:
    """The names say what was made, as those of the command line: a.2x.x4plus.jpg."""
    paths: dict[str, list[str]] = {}
    for root, path in sources:
        paths.setdefault(root, []).append(path)
    cleaned = f".clean-{wanted.settings.clean}" if wanted.settings.clean else ""
    said = f"{wanted.scale}x.{wanted.engine}{cleaned}"
    return {
        (root, path): Target(
            str(PurePosixPath(root, PurePosixPath(path).parent, f"{stem}.{said}")),
            likely_suffix(path, wanted.settings),
        )
        for root, its in paths.items()
        for path, stem in placing.stems(media.root_dir(settings, root), its, media.PHOTO_RE).items()
    }


def sort_out(
    session: Session,
    settings: Settings,
    wanted: Recipe,
    photos: list[schemas_photos.PhotoPath],
    keep_both: bool,
) -> _Sorted:
    found = _Sorted(_choose(settings, photos))
    named = _targets(settings, wanted, found.chosen.sources)
    targets = {source: target for source, target in named.items() if target.fits}
    found.too_long = len(named) - len(targets)

    def place(some: dict[Source, Target]) -> None:
        placed = list(
            placing.placed(
                session, settings, some, keep_both,
                lambda job: job.photo_settings == wanted.settings.model_dump(),
            )
        )  # fmt: skip
        new = {source: target for source, target, live in placed if live is None}
        found.new |= new
        found.already += len(placed) - len(new)
        found.finished += len(some) - len(placed)

    place(targets)
    place(_look_at_new(settings, wanted, targets, found))
    # In the order in which they were asked for.
    found.new = {source: found.new[source] for source in named if source in found.new}
    return found


def _look_at_new(
    settings: Settings, wanted: Recipe, targets: dict[Source, Target], found: _Sorted
) -> dict[Source, Target]:
    """Leaves out the new ones that are not taken. Those whose result gets another extension than their name lets
    expect are taken out too, and are to be placed again."""
    files = {source: media.resolve_photo(settings, *source) for source in found.new}
    known = photo_files.read(settings, list(files.values()), most=OPENED, within_s=OPENED_WITHIN_S)
    again = {}
    for source, file in files.items():
        facts = known.get(file)
        if facts is None:
            continue
        try:
            if isinstance(facts, str):
                raise formats.Refused(facts)
            suffix = result_suffix(facts, wanted.scale, wanted.settings)
        except formats.Refused as why:
            found.chosen.refused[source] = str(why)
            del found.new[source]
            continue
        found.facts[source] = facts
        if suffix != targets[source].ending:
            again[source] = Target(targets[source].name, suffix)
            del found.new[source]
    return again


def _asked(
    session: Session, settings: Settings, request: schemas_photos.PhotoJobsRequest
) -> tuple[Recipe, _Sorted]:
    wanted = recipe(session, settings, request)
    if request.card is not None:
        cards.require(session, request.card)
    keep_both = request.on_existing == "keep_both"
    return wanted, sort_out(session, settings, wanted, request.photos, keep_both)


def plan(
    session: Session, settings: Settings, request: schemas_photos.PhotoJobsRequest
) -> schemas_photos.PhotoPlan:
    """What queue would do now."""
    wanted, found = _asked(session, settings, request)
    unread = len(found.new) - len(found.facts)
    time_s = size_bytes = None
    if found.new and found.facts:
        rates = photo_estimates.Rates(session)
        pixels = {source: facts.pixels for source, facts in found.facts.items()}
        usual = sum(pixels.values()) // len(pixels)
        every = [
            (PurePosixPath(target).suffix, pixels.get(source, usual))
            for source, target in found.new.items()
        ]
        cards_at_it = 1 if request.card is not None else photo_estimates.working(session)
        time_s = rates.time(
            wanted.work, sum(size for _, size in every), min(cards_at_it, len(every))
        )
        size_bytes = rates.size(wanted.scale, wanted.settings, every)
    return schemas_photos.PhotoPlan(
        label=uploads.readable(session, found.chosen.label),
        new=len(found.new),
        unread=unread,
        time_s=time_s,
        size_bytes=size_bytes,
        **found.left_out(),
    )


def queue(
    session: Session, settings: Settings, request: schemas_photos.PhotoJobsRequest
) -> schemas_photos.QueuedPhotos:
    """The lane of a card finds them by itself (worker/photos.py)."""
    wanted, found = _asked(session, settings, request)
    return store(session, wanted, found, request.card)


def store(
    session: Session, wanted: Recipe, found: _Sorted, card: int | None = None
) -> schemas_photos.QueuedPhotos:
    batch = None
    if found.new:
        batch = Batch(label=uploads.readable(session, found.chosen.label))
        batches_repo.add(session, batch)
        session.flush()
        repo.add_jobs(
            session,
            [
                {
                    "root": source[0],
                    "path": source[1],
                    "media": "photo",
                    "batch_id": batch.id,
                    "status": "queued",
                    "card": card,
                    "target": target,
                    "pixels": facts.pixels if (facts := found.facts.get(source)) else None,
                    **wanted.fields(),
                }
                for source, target in found.new.items()
            ],
        )
    placing.commit(session)
    return schemas_photos.QueuedPhotos(
        batch=batches.to_wire(session, [batch])[0] if batch else None, **found.left_out()
    )
