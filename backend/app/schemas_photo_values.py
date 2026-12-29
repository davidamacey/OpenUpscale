"""What describes a photo, in requests, answers and stored rows. Imported by schemas.py and schemas_photos.py.

The lists are those of photos/formats.py (OUTPUT_FORMATS), runner/tiles.py (the scales) and `openupscale.sh photo`
(the clean-up), and must match them. PhotoSettings has the field names of the runner's jobs. Media and PhotoScale are
also in the checks of the tables: another value needs a migration.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Larger than any side of a photo that is taken, and small enough for the database's integers.
MAX_SIDE = 200_000_000

Media = Literal["video", "photo"]
PhotoKind = Literal["photo", "web-photo", "old-photo", "drawing", "text"]
PhotoScale = Literal[2, 4]
PhotoFormat = Literal["same", "jpeg", "png", "tiff"]
PhotoClean = Literal["jpeg", "noise"]


class PhotoSettings(BaseModel):
    """How a photo is cleaned and written."""

    format: PhotoFormat = Field(
        default="same",
        description="same: HEIC, WebP and AVIF become JPEG, or PNG with transparency",
    )
    quality: int = Field(default=95, ge=1, le=100, description="of a JPEG")
    clean: PhotoClean | None = Field(default=None, description="removed before it is enlarged")
    location: bool = Field(default=True, description="keep where it was taken")


class Area(BaseModel):
    """A part of a photo, in pixels of the source once it is upright."""

    x: int = Field(ge=0, le=MAX_SIDE)
    y: int = Field(ge=0, le=MAX_SIDE)
    w: int = Field(ge=1, le=MAX_SIDE)
    h: int = Field(ge=1, le=MAX_SIDE)
