"""A picture file as an upright array, with what has to go into the result."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Photo:
    pixels: np.ndarray  # H x W x 3 or 1, uint8 or uint16, upright
    alpha: np.ndarray | None  # H x W, same depth
    profile: bytes | None  # goes into the result as it is
    notes: tuple[str, ...]  # what was dropped or converted, for the user


def read(path: Path) -> Photo:
    raise NotImplementedError
