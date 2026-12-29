"""Every fixed choice for photos, with its words, and the model that each kind of photo gets."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app import schemas, schemas_photos
from app.repositories import state
from app.schemas_photo_values import PhotoClean, PhotoKind, PhotoSettings
from app.services.engines import CLEANERS
from photos import formats

DEFAULTS = schemas_photos.PhotoRecipe()
# value: (label, help)
KINDS: dict[PhotoKind, tuple[str, str]] = {
    "photo": ("Photo", "From a camera or a phone."),
    "web-photo": ("Photo from the web", "Small or strongly compressed, or sent by a messenger."),
    "old-photo": ("Old photo", "A scanned print, slide or negative."),
    "drawing": ("Drawing", "Cartoons, anime and line art."),
    "text": ("Text", "Screenshots, scans and signs with lettering."),
}
# Until one is judged best.
SUGGESTED: dict[PhotoKind, str] = {
    "photo": formats.DEFAULT_PHOTO_ENGINE,
    "web-photo": "webphoto",
    "old-photo": formats.DEFAULT_PHOTO_ENGINE,
    "drawing": "anime6b",
    "text": "text2hd",
}
SCALES = {
    2: ("2x", "Twice as wide and high: four times the pixels."),
    4: ("4x", "Four times as wide and high: sixteen times the pixels."),
}
FORMATS = {
    "same": (
        "As the photo",
        "JPEG, PNG and TIFF stay what they are. HEIC, WebP and AVIF become JPEG, or PNG with transparency.",
    ),
    "jpeg": ("JPEG", "Small files that open everywhere. No transparency."),
    "png": ("PNG", "Without loss, and several times larger."),
    "tiff": ("TIFF", "Without loss, for editing and printing."),
}
CLEANS: dict[PhotoClean, tuple[str, str]] = {
    "jpeg": ("Compression marks", "Takes away the blocks and halos of a strongly compressed JPEG."),
    "noise": ("Noise", "Takes away grain and noise, and a little fine texture."),
}


def best(session: Session, kind: PhotoKind) -> str:
    """The model judged best for this kind of photo, and until one is judged the suggested one."""
    judged = {source_kind: engine for source_kind, engine, _ in state.profiles(session)}
    return judged.get(kind, SUGGESTED[kind])


def _choices[C: schemas.Choice](kind: type[C], words: dict, default: object = None) -> list[C]:
    return [
        kind(value=value, label=label, help=text, default=value == default)
        for value, (label, text) in words.items()
    ]


def listing(session: Session) -> schemas_photos.PhotoOptions:
    return schemas_photos.PhotoOptions(
        kinds=[
            schemas_photos.PhotoKindChoice(
                value=value, label=label, help=text, default=value == DEFAULTS.kind,
                engine=best(session, value),
            )
            for value, (label, text) in KINDS.items()
        ],
        scales=_choices(schemas_photos.PhotoScaleChoice, SCALES, DEFAULTS.scale),
        formats=_choices(schemas_photos.PhotoFormatChoice, FORMATS, DEFAULTS.settings.format),
        cleans=[
            schemas_photos.PhotoCleanChoice(
                value=value, label=label, help=text, default=False, engine=CLEANERS[value]
            )
            for value, (label, text) in CLEANS.items()
        ],
        extensions=sorted(formats.PHOTO_EXTENSIONS),
        limits=schemas_photos.PhotoLimits(
            source_pixels=formats.MAX_SOURCE_PIXELS,
            source_bytes=formats.MAX_SOURCE_BYTES,
            result_pixels=formats.MAX_RESULT_PIXELS,
            jpeg_side=formats.MAX_JPEG_SIDE,
        ),
    )  # fmt: skip


def in_words(engine: str, scale: int, settings: PhotoSettings) -> str:
    """What is made, in one line."""
    cleaned = f", {CLEANS[settings.clean][0].lower()} removed" if settings.clean else ""
    return f"{engine} at {scale}x{cleaned}"
