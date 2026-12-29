"""From a file to upright colour bands, alpha and profile, not yet computed where libvips can wait."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from photos import heif
from photos.colour import settle
from photos.inspect import Facts
from photos.libvips import load, pyvips


@dataclass(frozen=True)
class Decoded:
    image: pyvips.Image  # 1 or 3 colour bands, uchar or ushort, upright
    alpha: pyvips.Image | None  # one band of the same depth
    profile: bytes | None
    notes: tuple[str, ...]


def decode(path: Path, facts: Facts) -> Decoded:
    """`facts` are those of inspect() for the same file.

    Raises:
        Refused: from pillow-heif. pyvips.Error: from libvips, here or when the pixels are asked for.
    """
    image = _heic(path) if facts.format == "heic" else _by_libvips(path, facts.format)
    if image.coding == "labq":
        image = image.labq2labs()
    bands = 4 if facts.kind == "cmyk" else facts.channels
    alpha = image.extract_band(bands) if facts.alpha else None
    colour = image.extract_band(0, n=bands).copy(interpretation=image.interpretation)
    colour, profile, notes = settle(colour, facts.kind, facts.colour)
    if alpha is not None and alpha.format != colour.format:
        alpha = (alpha * 257).cast("ushort")
    return Decoded(colour, alpha, profile, (*facts.notes, *notes))


def _by_libvips(path: Path, format_: str) -> pyvips.Image:
    # autorot turns the pixels for all eight EXIF values and removes the tag. libheif has turned an AVIF.
    image = load(str(path), format_).autorot()
    if format_ == "avif" and image.format == "ushort":
        # 10 and 12 bits arrive shifted to the top of 16: repeat the top bits below, so white is 65535.
        bits = image.get("bits-per-sample")
        if 8 < bits < 16:
            image = (
                (image + (image >> bits)).cast("ushort").copy(interpretation=image.interpretation)
            )
    return image


def _heic(path: Path) -> pyvips.Image:
    pixels = heif.pixels(path)
    height, width, bands = pixels.shape
    wide = pixels.dtype.itemsize == 2
    image = pyvips.Image.new_from_memory(
        pixels.data, width, height, bands, "ushort" if wide else "uchar"
    )
    if bands < 3:
        return image.copy(interpretation="grey16" if wide else "b-w")
    return image.copy(interpretation="rgb16" if wide else "srgb")
