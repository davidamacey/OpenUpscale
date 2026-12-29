"""Small pictures and areas for the browser: upright, in sRGB, without metadata, as WebP."""

from __future__ import annotations

import sys
from pathlib import Path

from photos.decode import Decoded, decode
from photos.formats import MAX_RESULT_PIXELS, Refused
from photos.inspect import inspect
from photos.libvips import pyvips

# The most a WebP holds (https://developers.google.com/speed/webp/faq).
MAX_SIDE = 16_383


def picture(
    source: Path,
    *,
    area: tuple[int, int, int, int] | None = None,
    max_side: int | None = None,
    lossless: bool = True,
) -> bytes:
    """A photo or a result as WebP.

    Args:
        area: x, y, width, height in pixels of the upright picture; None is all of it.
        max_side: shrink until neither side is longer. Nothing is enlarged.

    Raises:
        Refused: the file is not taken or damaged.
        ValueError: the area is not inside the picture, or a side is too long for WebP.
    """
    facts = inspect(source, max_pixels=MAX_RESULT_PIXELS, max_bytes=sys.maxsize)
    if area is not None:
        x, y, width, height = area
        if (
            min(x, y) < 0
            or min(width, height) < 1
            or x + width > facts.width
            or y + height > facts.height
        ):
            raise ValueError(f"the area {area} is not inside {facts.width} x {facts.height}")
    try:
        image = _shown(decode(source, facts))
        if area is not None:
            image = image.crop(*area)
        if max_side is not None:
            image = image.thumbnail_image(max_side, height=max_side, size="down")
        if max(image.width, image.height) > MAX_SIDE:
            raise ValueError(f"a side is over {MAX_SIDE} pixels: ask for an area or a smaller size")
        return image.webpsave_buffer(lossless=lossless, keep=0)
    except pyvips.Error as error:
        raise Refused(f"it is damaged: {error.detail.strip() or error.message}") from error


def _shown(decoded: Decoded) -> pyvips.Image:
    """8 bits of sRGB, with the alpha band if there is one."""
    image = decoded.image
    if decoded.profile:
        image = image.copy()
        image.set_type(pyvips.GValue.blob_type, "icc-profile-data", decoded.profile)
        image = image.icc_transform("srgb", embedded=True, intent="relative", depth=8)
    elif image.format == "ushort":
        image = _eight_bits(image, "b-w" if image.bands == 1 else "srgb")
    if decoded.alpha is None:
        return image
    alpha = decoded.alpha
    if alpha.format == "ushort":
        alpha = _eight_bits(alpha, "b-w")
    return image.bandjoin(alpha)


def _eight_bits(image: pyvips.Image, interpretation: str) -> pyvips.Image:
    return (image / 257).rint().cast("uchar").copy(interpretation=interpretation)
