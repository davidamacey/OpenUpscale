"""The HTTP contract of what only photos have. What they share with videos is in schemas.py."""

from __future__ import annotations

from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.schemas import Batch, Choice, MediaEntry, OnExisting, Page, Range, StoredText, without_nul
from app.schemas_photo_values import (
    Area,
    PhotoClean,
    PhotoFormat,
    PhotoKind,
    PhotoScale,
    PhotoSettings,
)

# In one request, and in all the folders it names.
MAX_PHOTOS = 10_000
MAX_REFUSALS_SHOWN = 100
# Of a preview's or a round's picture, on each side: both sides at the true pixels of a large screen.
MAX_SHOWN_PIXELS = 2048

RootName = Annotated[str, StringConstraints(min_length=1, max_length=32)]
PathText = Annotated[StoredText, StringConstraints(max_length=4096)]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(without_nul),
]
EngineName = Annotated[str, StringConstraints(min_length=1, max_length=32)]
# x,y,w,h as in Area.
AreaText = Annotated[str, StringConstraints(pattern=r"^\d{1,9},\d{1,9},\d{1,9},\d{1,9}$")]


class PhotoKindChoice(Choice):
    value: PhotoKind
    engine: str = Field(description="the model that is used when none is named")


class PhotoScaleChoice(Choice):
    value: PhotoScale


class PhotoFormatChoice(Choice):
    value: PhotoFormat


class PhotoCleanChoice(Choice):
    value: PhotoClean
    engine: str = Field(description="the model that does it, which has to be installed")


class PhotoLimits(BaseModel):
    source_pixels: int
    source_bytes: int
    result_pixels: int
    jpeg_side: int = Field(description="the most pixels on one side of a JPEG")


class PhotoOptions(BaseModel):
    """Every fixed choice for photos, in the order to show it."""

    kinds: list[PhotoKindChoice]
    scales: list[PhotoScaleChoice]
    formats: list[PhotoFormatChoice]
    cleans: list[PhotoCleanChoice] = Field(description="none of them is the default")
    extensions: list[str] = Field(description="of the files that are taken, with the dot")
    limits: PhotoLimits


class PhotoFolder(Page[MediaEntry]):
    """Folders first, then the photos."""

    others: int = Field(description="files in this folder that are not photos")


class PhotoInfo(BaseModel):
    """From the header of the file. A photo that is not taken gets an error with the reason instead."""

    width: int = Field(description="once it is upright")
    height: int
    size_bytes: int
    format: str = Field(description="for example JPEG, by its content and not its name")
    bits: int = Field(description="8 or 16 for each colour")
    colour: str = Field(description="for people: its colour profile, or what it is without one")
    alpha: bool
    notes: list[str] = Field(description="what will be dropped or converted, for people")


class PhotoPath(BaseModel):
    root: RootName
    path: PathText = Field(description="a photo, or a folder for every photo below it")


class PhotoRecipe(BaseModel):
    """What to make of a photo."""

    scale: PhotoScale = 2
    kind: PhotoKind = "photo"
    engine: EngineName | None = Field(default=None, description="null: the best for this kind")
    settings: PhotoSettings = PhotoSettings()


class PhotoJobsRequest(PhotoRecipe):
    photos: list[PhotoPath] = Field(min_length=1, max_length=MAX_PHOTOS)
    on_existing: OnExisting = Field(
        default="skip", description="what to do when a finished file has the name already"
    )
    card: int | None = Field(default=None, ge=0, description="the number of a card; null: any")


class Refusal(BaseModel):
    path: str
    reason: str = Field(description="in one line, for people")


class PhotosLeftOut(BaseModel):
    already: int = Field(description="photos that were queued or running already")
    finished: int = Field(description="photos left out because their finished file is there")
    skipped: int = Field(description="photos left out because their name is not valid UTF-8")
    too_long: int = Field(
        description="photos left out because the name of their upscale would be longer than 255 bytes"
    )
    refused: int = Field(description="photos that are not taken")
    refusals: list[Refusal] = Field(description="the first of them", max_length=MAX_REFUSALS_SHOWN)


class PhotoPlan(PhotosLeftOut):
    """What a request for jobs would do now."""

    label: str = Field(description="the file or folder, or how many were chosen")
    new: int = Field(description="photos that would be queued")
    unread: int = Field(
        description="how many of the new ones were not opened yet: they may be refused when their turn comes"
    )
    time_s: Range | None = Field(description="for all of the new ones; null while it is not known")
    size_bytes: Range | None = Field(description="of all the results; null while it is not known")


class QueuedPhotos(PhotosLeftOut):
    """What became of a request for jobs."""

    batch: Batch | None = Field(description="null when no job was made")


class PhotoPreviewRequest(BaseModel):
    root: RootName
    path: PathText
    area: Area | None = Field(
        default=None,
        description="null: from the middle, as large as it can be. A smaller photo is shown whole",
    )
    settings: list[PhotoRecipe] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def _can_be_shown(self) -> Self:
        if self.area:
            check_shown(self.area, max(asked.scale for asked in self.settings))
        return self


class PhotoClipRequest(BaseModel):
    root: RootName
    path: PathText
    area: Area


class PhotoRoundRequest(BaseModel):
    """A blind round of photos: the same area from each model."""

    name: Name
    source_kind: PhotoKind
    held_out: bool = False
    scale: PhotoScale = 2
    clips: list[PhotoClipRequest] = Field(min_length=1, max_length=8)
    engines: list[EngineName] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def _can_be_shown(self) -> Self:
        for clip in self.clips:
            check_shown(clip.area, self.scale)
        return self


def check_shown(area: Area, scale: int) -> None:
    most = MAX_SHOWN_PIXELS // scale
    if max(area.w, area.h) > most:
        raise ValueError(f"at {scale}x the area can be at most {most} x {most} pixels")


class PhotoPresetRequest(PhotoRecipe):
    name: Name
    default: bool = Field(
        default=False, description="what Photos starts with; no other preset is the default then"
    )


class PhotoPreset(PhotoPresetRequest):
    id: UUID
    uses: str = Field(description="the model a photo queued now gets")
    installed: bool = Field(description="that model is downloaded")
    summary: str = Field(description="what will be made, in one line")
