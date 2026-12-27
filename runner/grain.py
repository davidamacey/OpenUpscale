"""Light film grain for the finished picture. Takes its array library first: torch on the card, numpy on the CPU."""

from __future__ import annotations

from typing import Any

# Spread, in steps of 8-bit brightness. A starting value, not yet judged by eye.
STRENGTH = 4.0
# About two pixels wide. Of grain as fine as a pixel, NVENC keeps a twentieth at Balanced, of this about half
# (docs/encoding.md).
WEIGHTS = tuple(weight / 64 for weight in (1, 6, 15, 20, 15, 6, 1))


def film_grain(xp: Any, noise: Any) -> Any:
    """Grain from independent normal noise of spread 1, (height, width)."""
    for axis in (0, 1):
        noise = sum(weight * xp.roll(noise, by, axis) for by, weight in enumerate(WEIGHTS))
    # What the averaging along the two axes took from the spread.
    return noise * (STRENGTH / sum(weight**2 for weight in WEIGHTS))
