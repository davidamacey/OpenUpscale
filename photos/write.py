"""Encode a result under a hidden temporary name, and move it into place once it is checked.

The files hold the pixels and the profile and nothing else; metadata.py adds the rest. Savers and their
options: https://www.libvips.org/API/current/class.Image.html (jpegsave, pngsave, tiffsave).
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import numpy as np

from photos.formats import SUFFIXES
from photos.libvips import pyvips
from photos.read import Photo

QUALITY = 95
# 72 dpi, in the pixels per millimetre that libvips counts in; its own default is 25.4 dpi.
_RESOLUTION = 72 / 25.4


def write(photo: Photo, target: Path, *, quality: int = QUALITY) -> Path:
    """Encode in the format of `target`'s suffix into a new hidden file beside it, and return that.

    Raises:
        ValueError: a suffix that is not written, or transparency for a JPEG.
        pyvips.Error: from the encoder, for example on a full disk. Nothing is left behind.
    """
    suffix = target.suffix.lower()
    if suffix not in SUFFIXES.values():
        raise ValueError(f"cannot write {suffix or 'a file without a suffix'}")
    if suffix == ".jpg" and photo.alpha is not None:
        raise ValueError("a JPEG cannot hold transparency")
    image = _image(photo, eight_bits=suffix == ".jpg")
    temporary = target.with_name(f".ou-{uuid.uuid4().hex[:16]}{suffix}")
    keep = pyvips.ForeignKeep.ICC
    try:
        if suffix == ".jpg":
            # libvips subsamples the chroma below quality 90 unless it is told not to.
            image.jpegsave(
                str(temporary), Q=quality, subsample_mode="off", optimize_coding=True, keep=keep
            )
        elif suffix == ".png":
            image.pngsave(str(temporary), keep=keep)
        else:
            image.tiffsave(str(temporary), compression="deflate", predictor="horizontal", keep=keep)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def place(temporary: Path, target: Path) -> None:
    """Give a finished file its name. Never overwrites.

    Raises:
        FileExistsError: something has the name already; `temporary` stays.
    """
    try:
        os.link(temporary, target)
    except FileExistsError:
        raise
    except OSError:
        # Some shares have no hard links: look, then rename.
        if os.path.lexists(target):
            raise FileExistsError(f"{target} exists") from None
        temporary.rename(target)
        return
    temporary.unlink()


def _image(photo: Photo, *, eight_bits: bool) -> pyvips.Image:
    pixels = photo.pixels
    if photo.alpha is not None:
        pixels = np.dstack((pixels, photo.alpha))
    if eight_bits and pixels.dtype == np.uint16:
        pixels = ((pixels.astype(np.uint32) + 128) // 257).astype(np.uint8)
    pixels = np.ascontiguousarray(pixels)
    height, width, bands = pixels.shape
    wide = pixels.dtype == np.uint16
    image = pyvips.Image.new_from_memory(
        pixels.data, width, height, bands, "ushort" if wide else "uchar"
    )
    grey = photo.pixels.shape[2] == 1
    interpretation = ("grey16" if wide else "b-w") if grey else ("rgb16" if wide else "srgb")
    image = image.copy(interpretation=interpretation, xres=_RESOLUTION, yres=_RESOLUTION)
    if photo.profile:
        image.set_type(pyvips.GValue.blob_type, "icc-profile-data", photo.profile)
    return image
