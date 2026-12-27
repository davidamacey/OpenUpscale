"""Windows of pictures for a model that looks at several at once: each begins with the last pictures of the one
before, and there the two results are faded into each other."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import islice
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

# Pictures two windows share. Two of SeedVR2's steps in time, of 4 pictures each.
OVERLAP = 8
# SeedVR2 takes 4n+1 pictures: one, and n steps. More than 16 steps gained 2% of speed on an A6000.
MAX_STEPS = 16
# Memory for the model's working values: per step and million pixels, as ComfyUI measured it for its own windows
# (comfy/ldm/seedvr/constants.py, SEEDVR2_CHUNK_GIB_PER_MPX_FRAME), and how much of it a window may take. Fixed, not
# what happens to be free: the same video has to give the same pictures again.
STEP_GIB_PER_MPX = 0.55
SIZES = {"seedvr2-3b": 13.0, "seedvr2-7b": 13.0}


@dataclass(frozen=True)
class Window:
    size: int
    overlap: int


def window_for(engine: str, width: int, height: int) -> Window:
    """For finished pictures of this size."""
    steps = int(SIZES[engine] / (STEP_GIB_PER_MPX * width * height / 1e6))
    return Window(4 * (min(MAX_STEPS, steps) - 1) + 1, OVERLAP)


def fade(overlap: int) -> list[float]:
    """The later window's share of each shared picture: a raised cosine over the middle third. Next to its edge a
    window knows only one side of a picture, so there the other one counts alone."""
    if overlap == 1:
        return [0.5]
    places = (min(1.0, max(0.0, 3 * i / (overlap - 1) - 1)) for i in range(overlap))
    return [0.5 - 0.5 * math.cos(math.pi * place) for place in places]


def run[A, B](
    items: Iterator[A],
    window: Window,
    model: Callable[[list[A]], list[B]],
    mix: Callable[[B, B, float], B],
) -> Iterator[tuple[A, B]]:
    """Every item with its result, in order. mix takes the earlier result, the later one and the later one's share."""
    shares = fade(window.overlap)
    batch = list(islice(items, window.size))
    before: list[B] = []
    while len(batch) > len(before):
        made = model(batch)
        made[: len(before)] = map(mix, before, made, shares)
        # A full window may be the last one too; then the next turn has nothing new and ends the loop.
        done = len(batch) - window.overlap if len(batch) == window.size else len(batch)
        yield from zip(batch[:done], made[:done], strict=True)
        before, batch = made[done:], batch[done:]
        batch += islice(items, window.size - len(batch))
    yield from zip(batch, before, strict=True)
