"""HEIC, and the colour numbers of AVIF, through pillow-heif (https://pillow-heif.readthedocs.io).

libheif applies the file's own turn and mirror (`irot`, `imir`) while it decodes, so the size and the
pixels that come from here are upright already, and the EXIF orientation must not be applied again.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pillow_heif

from photos.formats import Refused

_ERRORS = (ValueError, EOFError, SyntaxError, RuntimeError, OSError)


@dataclass(frozen=True)
class Header:
    width: int
    height: int
    depth: int  # of the pixels as they are given out: 8 or 16
    channels: int  # colour channels, without alpha
    alpha: bool
    pictures: int
    icc: bytes | None
    cicp: tuple[int, int] | None  # the nclx colour primaries and transfer function
    notes: tuple[str, ...]


def header(path: Path) -> Header:
    """What the file says about its primary picture. Nothing is decoded."""
    try:
        file = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
        image = file[file.primary_index]
        info: dict[str, Any] = image.info
        nclx = info.get("nclx_profile")
        auxiliary = " ".join(info.get("aux", {})).lower()
        notes = []
        if "gainmap" in auxiliary:
            notes.append("the HDR gain map was left out")
        if info.get("depth_images") or "matte" in auxiliary:
            notes.append("the depth map was left out")
        return Header(
            width=image.size[0],
            height=image.size[1],
            depth=8 if info.get("bit_depth", 8) <= 8 else 16,
            channels=1 if image.mode.startswith("L") else 3,
            alpha=image.has_alpha,
            pictures=len(file),
            icc=info.get("icc_profile"),
            cicp=(nclx["color_primaries"], nclx["transfer_characteristics"]) if nclx else None,
            notes=tuple(notes),
        )
    except _ERRORS as error:
        raise Refused(f"it is damaged or of a kind that cannot be read: {error}") from error


def pixels(path: Path) -> np.ndarray:
    """The primary picture, H x W x channels (alpha last, not premultiplied), over the full range of its depth."""
    try:
        file = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
        image = file[file.primary_index]
        data = np.array(image)
        info: dict[str, Any] = image.info
        bits = info.get("bit_depth", 8)
    except _ERRORS as error:
        raise Refused(f"it is damaged: {error}") from error
    if data.ndim == 2:
        data = data[:, :, None]
    if bits > 8:
        # 10 and 12 bits arrive shifted to the top of 16: repeat the top bits below, so white is 65535.
        data |= data >> bits
    if image.premultiplied_alpha:
        data = _unpremultiply(data)
    return data


def _unpremultiply(data: np.ndarray) -> np.ndarray:
    top = np.iinfo(data.dtype).max
    alpha = data[:, :, -1:].astype(np.float32)
    colour = data[:, :, :-1] * (top / np.maximum(alpha, 1))
    data[:, :, :-1] = np.clip(np.rint(colour), 0, top)
    return data
