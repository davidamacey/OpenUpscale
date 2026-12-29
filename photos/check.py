"""Read a result back before it gets its name: size, profile, orientation, not black, colour drift."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from photos.formats import MAX_RESULT_PIXELS, Refused
from photos.inspect import inspect
from photos.libvips import pyvips
from photos.read import Photo, load

# Colour is compared on averages over cells of 8 x 8 source pixels, so that new detail does not count.
_CELL = 8
_BLOCK = 8  # cells: 64 source pixels
MAX_MEAN_DIFFERENCE = 1.0  # CIEDE2000
MAX_BLOCK_DIFFERENCE = 3.0
# A cell that is less opaque than this on average is not compared: its colour can hardly be seen.
_SEEN = 0.1


class CheckFailed(Exception):
    """A result that is not to be kept; the message says what is wrong."""


def check(result: Path, source: Photo, scale: int) -> tuple[float, float]:
    """Compare the file `result` with `source`, as read() gave it, enlarged `scale` times.

    Returns:
        The colour drift in CIEDE2000: the mean, and that of the worst block of 64 source pixels.

    Raises:
        CheckFailed
    """
    try:
        facts = inspect(result, max_pixels=MAX_RESULT_PIXELS, max_bytes=sys.maxsize)
        if facts.orientation != 1:
            raise CheckFailed(f"the result still has orientation {facts.orientation}")
        out = load(result, facts)
    except Refused as error:
        raise CheckFailed(f"the result cannot be read: {error}") from error
    height, width, channels = source.pixels.shape
    if out.pixels.shape[:2] != (height * scale, width * scale):
        raise CheckFailed(
            f"the result has the size {out.pixels.shape[1]} x {out.pixels.shape[0]}, "
            f"not {width * scale} x {height * scale}"
        )
    if out.pixels.shape[2] != channels:
        raise CheckFailed(f"the result has {out.pixels.shape[2]} colour channels, not {channels}")
    if (out.alpha is None) != (source.alpha is None):
        raise CheckFailed("the result has not the transparency of the source")
    if out.profile != source.profile:
        raise CheckFailed("the result has not the colour profile it should have")
    if source.pixels.any() and not out.pixels.any():
        raise CheckFailed("the result is black")
    mean, worst = _drift(source, out, scale)
    if mean > MAX_MEAN_DIFFERENCE or worst > MAX_BLOCK_DIFFERENCE:
        raise CheckFailed(
            f"the colour of the result has moved: {mean:.1f} on average (limit "
            f"{MAX_MEAN_DIFFERENCE:.0f}), {worst:.1f} in the worst block (limit {MAX_BLOCK_DIFFERENCE:.0f})"
        )
    return mean, worst


def _drift(source: Photo, out: Photo, scale: int) -> tuple[float, float]:
    """The mean CIEDE2000 difference of the cells, and that of the worst block of cells."""
    before, seen_before = _cells(source, _CELL)
    after, seen_after = _cells(out, _CELL * scale)
    seen = (seen_before.numpy() > _SEEN) & (seen_after.numpy() > _SEEN)
    if not seen.any():
        return 0.0, 0.0
    # A cell at the edge counts for the pixels it has.
    share = coverage(*source.pixels.shape[:2], _CELL)
    difference = _lab(before, source.profile).dE00(_lab(after, source.profile)).numpy()
    difference = np.where(seen, difference, 0) * share
    return float(difference.sum() / share[seen].sum()), _worst_block(difference, share)


def coverage(height: int, width: int, side: int) -> np.ndarray:
    """How much of each square of `side` pixels lies within a picture of this size: 1, or less at two edges."""
    down, across = (
        np.minimum(side, length - np.arange(0, length, side)) / side for length in (height, width)
    )
    return np.outer(down, across)


def _worst_block(difference: np.ndarray, share: np.ndarray) -> float:
    """The highest mean of a block. The last ones end where the picture does, so each is as large as the others."""
    starts, ends = [], []
    for length in difference.shape:
        first = np.arange(0, max(length - _BLOCK, 0) + 1, _BLOCK)
        starts.append(np.union1d(first, max(length - _BLOCK, 0)))
        ends.append(np.minimum(starts[-1] + _BLOCK, length))

    def sums(cells: np.ndarray) -> np.ndarray:
        up_to = np.pad(cells.cumsum(0, np.float64).cumsum(1), ((1, 0), (1, 0)))
        rows = up_to[ends[0]] - up_to[starts[0]]
        return rows[:, ends[1]] - rows[:, starts[1]]

    return float((sums(difference) / sums(share)).max())


def _cells(photo: Photo, cell: int) -> tuple[pyvips.Image, pyvips.Image]:
    """The mean colour, 0 to 1, of each cell of `cell` pixels, over what is visible, and how much is.

    What is outside the picture is not visible. Both are small and kept in memory, so that the full picture is gone
    through only here.
    """
    top = np.iinfo(photo.pixels.dtype).max
    colour = _image(photo.pixels) / top
    if photo.alpha is None:
        visible = pyvips.Image.new_from_array(coverage(*photo.pixels.shape[:2], cell))
    else:
        alpha = _image(photo.alpha[:, :, None]) / top
        visible = _shrink(alpha, cell).copy_memory()
        colour *= alpha
    means = _shrink(colour, cell) / (visible > 0).ifthenelse(visible, 1)
    return means.copy_memory(), visible


def _image(array: np.ndarray) -> pyvips.Image:
    height, width, bands = array.shape
    band_format = "ushort" if array.dtype == np.uint16 else "uchar"
    return pyvips.Image.new_from_memory(
        np.ascontiguousarray(array).data, width, height, bands, band_format
    )


def _shrink(image: pyvips.Image, factor: int) -> pyvips.Image:
    """Box averages; the last cells are filled up with zeros."""
    width = -(-image.width // factor) * factor
    height = -(-image.height // factor) * factor
    return image.embed(0, 0, width, height).shrink(factor, factor)


def _lab(colour: pyvips.Image, profile: bytes | None) -> pyvips.Image:
    grey = colour.bands == 1
    image = (
        (colour * 65535).rint().cast("ushort").copy(interpretation="grey16" if grey else "rgb16")
    )
    if not profile:
        return image.colourspace("lab")
    image.set_type(pyvips.GValue.blob_type, "icc-profile-data", profile)
    return image.icc_import(embedded=True, intent="relative")
