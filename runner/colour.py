"""Picture colours: 8-bit YUV to RGB and back, in float, as zimg (ffmpeg's zscale) does it.

Written by hand because no GPU library in reach does it for video: CV-CUDA converts full-range NV12 only.
Every function takes its array library first: torch in the runner, numpy in the tests without a GPU.
"""

from __future__ import annotations

from typing import Any

# Share of red and of blue in brightness.
WEIGHTS = {"bt601": (0.299, 0.114), "bt709": (0.2126, 0.0722)}
# Spread of the film grain, of 255: light. A starting value, not yet judged by eye.
GRAIN = 3.0


def _blend(left: Any, right: Any) -> Any:
    return (left + right) / 2


def _shift(xp: Any, rows: Any, by: int) -> Any:
    """Move the last axis by one place, repeating the picture's edge."""
    if by > 0:
        return xp.concat((rows[..., 1:], rows[..., -1:]), -1)
    return xp.concat((rows[..., :1], rows[..., :-1]), -1)


def _double(xp: Any, rows: Any, first: Any, second: Any) -> Any:
    """Interleave two versions of the last axis, which makes it twice as long."""
    return xp.stack((first, second), -1).reshape(*rows.shape[:-1], rows.shape[-1] * 2)


def grow_chroma(xp: Any, chroma: Any) -> Any:
    """4:2:0 colour to the size of the brightness, linearly. A colour sample sits on the left one of its
    two columns and half way between its two lines, as in MPEG-2, MPEG-4, H.264 and HEVC."""
    wide = _double(xp, chroma, chroma, _blend(chroma, _shift(xp, chroma, 1)))
    lines = xp.swapaxes(wide, -1, -2)
    above = 0.75 * lines + 0.25 * _shift(xp, lines, -1)
    below = 0.75 * lines + 0.25 * _shift(xp, lines, 1)
    return xp.swapaxes(_double(xp, lines, above, below), -1, -2)


def shrink_chroma(xp: Any, chroma: Any) -> Any:
    """The way back: weights 1 2 1 across the columns, and the mean of the two lines."""
    around = _blend(_shift(xp, chroma, -1), _shift(xp, chroma, 1))
    left = _blend(chroma, around)[..., ::2]
    return _blend(left[..., ::2, :], left[..., 1::2, :])


def to_rgb(xp: Any, y: Any, u: Any, v: Any, matrix: str, full_range: bool = False) -> Any:
    """Planes of 0 to 255 in float to (3, height, width) in 0 to 1. Colour planes may be 4:2:0 or 4:4:4."""
    red, blue = WEIGHTS[matrix]
    if u.shape != y.shape:
        u, v = grow_chroma(xp, xp.stack((u, v), 0))
    y = y / 255 if full_range else (y - 16) / 219
    reach = 255 if full_range else 224
    cb, cr = (u - 128) / reach, (v - 128) / reach
    r = y + 2 * (1 - red) * cr
    b = y + 2 * (1 - blue) * cb
    g = (y - red * r - blue * b) / (1 - red - blue)
    return xp.clip(xp.stack((r, g, b), 0), 0, 1)


def to_nv12(xp: Any, rgb: Any, bits: int = 8, grain: Any = 0.0) -> tuple[Any, Any]:
    """(3, height, width) in 0 to 1 to BT.709 limited range: (height, width) and (height/2, width/2, 2),
    rounded to values of so many bits, but still in float. grain: added to the brightness, in steps of 8 bits."""
    unit = 2 ** (bits - 8)
    red, blue = WEIGHTS["bt709"]
    r, g, b = xp.clip(rgb, 0, 1)
    y = red * r + (1 - red - blue) * g + blue * b
    colour = xp.stack(((b - y) / (2 * (1 - blue)), (r - y) / (2 * (1 - red))), 0)
    colour = shrink_chroma(xp, colour)
    pairs = xp.stack((colour[0], colour[1]), -1)
    luma = xp.clip(xp.round((16 + 219 * y + grain) * unit), 0, 256 * unit - 1)
    return luma, xp.round((128 + 224 * pairs) * unit)
