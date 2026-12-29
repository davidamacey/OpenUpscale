"""A picture file as an upright array, with what has to go into the result."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from photos.decode import Decoded, decode
from photos.formats import Refused
from photos.inspect import Facts, inspect
from photos.libvips import pyvips


@dataclass(frozen=True)
class Photo:
    pixels: np.ndarray  # H x W x 3 or 1, uint8 or uint16, upright
    alpha: np.ndarray | None  # H x W, same depth
    profile: bytes | None  # goes into the result as it is
    notes: tuple[str, ...]  # what was dropped or converted, for the user


def read(path: Path) -> Photo:
    """Decode a picture. Colour under full transparency is that of the nearest visible pixel.

    Raises:
        Refused: it is not taken, or it is damaged; the message says why.
    """
    return load(path, inspect(path))


def load(path: Path, facts: Facts) -> Photo:
    """read() for a file that inspect() has seen already, perhaps with other limits."""
    try:
        decoded = decode(path, facts)
        return _materialise(decoded)
    except pyvips.Error as error:
        raise Refused(f"it is damaged: {error.detail.strip() or error.message}") from error


def _materialise(decoded: Decoded) -> Photo:
    pixels = _array(decoded.image)
    alpha = None
    if decoded.alpha is not None:
        alpha = _array(decoded.alpha)[:, :, 0]
        pixels = _fill_hidden(pixels, alpha)
    return Photo(pixels, alpha, decoded.profile, decoded.notes)


def _array(image: pyvips.Image) -> np.ndarray:
    return image.numpy().reshape(image.height, image.width, image.bands)


def _fill_hidden(pixels: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Give fully transparent pixels the colour of the nearest visible one, or a model draws a fringe."""
    visible = alpha > 0
    if visible.all() or not visible.any():
        return pixels
    # vips_fill_nearest fills the pixels that are zero in every band, so mark the visible ones apart.
    wider = np.uint16 if pixels.dtype == np.uint8 else np.uint32
    marked = (pixels.astype(wider) + 1) * visible[:, :, None]
    height, width, bands = pixels.shape
    band_format = "ushort" if wider is np.uint16 else "uint"
    image = pyvips.Image.new_from_memory(marked.data, width, height, bands, band_format)
    return (_array(image.fill_nearest()) - 1).astype(pixels.dtype)
