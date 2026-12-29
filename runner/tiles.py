"""A photo through the models in tiles, so that its size does not depend on the memory of the card.

Written by hand: Spandrel says how a model takes tiles, and has no code to cut them. This part knows nothing of
PyTorch; photo_models.py does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal, Protocol

import numpy as np
import pyvips

from photos.check import coverage

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    from photos.read import Photo

# A card without room gets tiles of half the size, down to this.
SMALLEST_TILE = 128
# The result is put together in 16 bits, whatever the photo has, and rounded once at the end.
DEEP = 65535
# The colour of the source is put back in what is larger than this, in its pixels: smaller is the model's work.
BLUR = 16
# The colours are compared as means of squares of so many pixels of the source, which is enough for that blur.
SQUARE = 8
# Models with windows (SCUNet, DAT2) see a picture in squares of up to this. Tiles begin at multiples of it, so that two
# neighbours have the same squares where one fades into the other. SCUNet left traces otherwise.
WINDOW = 64


class NoRoom(RuntimeError):
    """The tile does not fit the memory of the card."""


class Stopped(Exception):
    """The caller asked for the end before the photo was done."""


class Model(Protocol):
    # How much larger the model itself makes a picture; 1 for one that cleans.
    scale: int
    # Pixels of the source on a side of one tile, and how many of them at each edge are only there to be seen. Even.
    tile: int
    margin: int

    def __call__(self, rgb: np.ndarray, scale: int, exact: bool) -> np.ndarray:
        """Height x width x 3, float32 of 0 to 1, to the same at `scale` times the size, whatever its own is.
        exact: in full precision, for a photo with 16 bits."""
        ...


@dataclass(frozen=True)
class Cut:
    """One tile along one axis, in pixels of the source."""

    # What the model sees, which can reach over the edges of the photo.
    seen: slice
    # What is used of its answer, within the photo.
    used: slice
    # How much each pixel of that counts, at the size of the result. The tiles' parts add up to 1.
    weight: np.ndarray


def cuts(length: int, tile: int, margin: int, scale: int) -> list[Cut]:
    """Tiles of one size. Two neighbours share a strip of `margin` pixels in which one fades into the other, and
    see `margin` / 2 pixels more, so what they made up at their edges is never used."""
    largest = tile - 2 * margin
    count = math.ceil(length / largest)
    core = min(largest, math.ceil(length / count / WINDOW) * WINDOW)
    half = margin // 2
    found = []
    for number in range(count):
        start, stop = number * core, (number + 1) * core
        used = slice(max(0, start - half), min(length, stop + half))
        at = np.arange(used.start * scale, used.stop * scale, dtype=np.float32) + 0.5
        weight = np.ones_like(at)
        if number > 0:
            weight = np.minimum(weight, (at - (start - half) * scale) / (margin * scale))
        if number < count - 1:
            weight = np.minimum(weight, ((stop + half) * scale - at) / (margin * scale))
        found.append(Cut(slice(start - margin, stop + margin), used, weight))
    return found


def _within(cut: Cut, scale: int) -> slice:
    """The used part in the picture that the model gives back."""
    return slice(
        (cut.used.start - cut.seen.start) * scale, (cut.used.stop - cut.seen.start) * scale
    )


def _mirrored(length: int, tile: int) -> np.ndarray:
    """For each pixel from `tile` before the photo to `tile` after it: which pixel of the photo stands there."""
    return np.pad(np.arange(length), tile, mode="reflect")


def _together(
    pixels: np.ndarray, chain: Sequence[Model], scale: int, tile: int, stop: Callable[[], bool]
) -> np.ndarray:
    height, width, channels = pixels.shape
    margin = sum(model.margin for model in chain)
    rows, columns = (_mirrored(length, tile) for length in (height, width))
    top = np.float32(np.iinfo(pixels.dtype).max)
    exact = pixels.dtype == np.uint16
    # Also one that is kept as red, green and blue: the models put specks of colour in it.
    grey = channels == 1 or (pixels == pixels[:, :, :1]).all()
    result = np.zeros((height * scale, width * scale, channels), np.uint16)
    across_cuts = cuts(width, tile, margin, scale)
    for down in cuts(height, tile, margin, scale):
        for across in across_cuts:
            if stop():
                raise Stopped
            seen = np.ix_(
                rows[down.seen.start + tile : down.seen.stop + tile],
                columns[across.seen.start + tile : across.seen.stop + tile],
            )
            rgb = pixels[seen] / top
            if channels == 1:
                rgb = np.repeat(rgb, 3, 2)
            for model in chain[:-1]:
                rgb = model(rgb, 1, exact)
            made = chain[-1](rgb, scale, exact)[_within(down, scale), _within(across, scale)]
            if grey:
                made = made.mean(2, keepdims=True)
            weight = down.weight[:, None, None] * across.weight[None, :, None]
            # Cut off, not rounded: the parts of a white pixel must not add up to more than 16 bits hold.
            part = (made.clip(0, 1) * weight * DEEP).astype(np.uint16)
            result[
                down.used.start * scale : down.used.stop * scale,
                across.used.start * scale : across.used.stop * scale,
            ] += part
    return result


def _with_colour_of(source: np.ndarray, made: np.ndarray, scale: int) -> np.ndarray:
    """`made`, in the depth of the source, with the source's colour in everything large. The idea of StableSR's
    colour correction (https://arxiv.org/abs/2305.07015), for any model."""
    top = np.iinfo(source.dtype).max

    def means(picture: np.ndarray, side: int) -> Any:
        """Of the squares, with zeros where one reaches over the edge."""
        height, width = (math.ceil(length / side) * side for length in picture.shape[:2])
        image = pyvips.Image.new_from_array(picture).embed(0, 0, width, height)
        return image.cast("float").shrink(side, side)

    def blurred(squares: Any) -> Any:
        """With nothing around them, where gaussblur alone would repeat the last one."""
        reach, width, height = 4 * BLUR // SQUARE, squares.width, squares.height
        wider = squares.embed(reach, reach, width + 2 * reach, height + 2 * reach)
        return wider.gaussblur(BLUR / SQUARE, precision="float").crop(reach, reach, width, height)

    drift = means(source, SQUARE) * (DEEP / top) - means(made, SQUARE * scale)
    # A square at the edge counts for the pixels it has. One line there would tint a wide strip otherwise.
    share = pyvips.Image.new_from_array(coverage(*source.shape[:2], SQUARE))
    # Worked out here: libvips would do it again for each part of the result.
    drift = (blurred(drift) / blurred(share)).copy_memory()
    height, width = made.shape[:2]
    drift = drift.resize(SQUARE * scale, kernel="linear").crop(0, 0, width, height)
    right = (pyvips.Image.new_from_array(made) + drift) * (top / DEEP)
    # The cast keeps values within the depth.
    return right.rint().cast("uchar" if top < DEEP else "ushort").numpy().reshape(made.shape)


def _sizes(chain: Sequence[Model]) -> Iterator[int]:
    """The tiles to try, largest first."""
    tile, margin = min(model.tile for model in chain), sum(model.margin for model in chain)
    if tile < 3 * margin:
        raise ValueError(f"tiles of {tile} pixels are too small for margins of {margin}")
    while tile >= 3 * margin:
        yield tile
        tile //= 2
        if tile < SMALLEST_TILE:
            return


def enlarge(
    photo: Photo, chain: Sequence[Model], scale: Literal[2, 4], stop: Callable[[], bool]
) -> Photo:
    """The photo at 2 or 4 times its size. chain: models that clean, then the one that enlarges. stop: asked before
    each tile. Raises Stopped, or NoRoom when not even the smallest tile fits the card."""
    full = None
    for tile in _sizes(chain):
        try:
            made = _together(photo.pixels, chain, scale, tile, stop)
        except NoRoom as error:
            full = error
        else:
            break
    else:
        raise NoRoom(f"not even a small tile fits the card: {full}") from full
    alpha = photo.alpha
    if alpha is not None:
        grown = pyvips.Image.new_from_array(alpha).resize(scale, kernel="lanczos3")
        alpha = grown.numpy()
    return replace(photo, pixels=_with_colour_of(photo.pixels, made, scale), alpha=alpha)
