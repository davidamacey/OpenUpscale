"""What the headers of PNG and TIFF files say and libvips does not report.

PNG chunks: https://www.w3.org/TR/png-3/ (cICP, acTL, gAMA, cHRM). TIFF 6.0: the first image
file directory, a count and then entries of twelve bytes.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PngChunks:
    animated: bool = False
    cicp: tuple[int, int] | None = None  # colour primaries and transfer function (ITU-T H.273)
    iccp: bool = False
    srgb: bool = False
    gamma: float | None = None  # decoding exponent: 2.2 for the usual gAMA of 0.45455
    chromaticities: tuple[tuple[float, float], ...] | None = None  # white, red, green, blue


def png_chunks(path: Path) -> PngChunks:
    """The chunks before the picture data. A file that breaks off gives what was there."""
    found: dict = {}
    with path.open("rb") as file:
        file.seek(8)
        while len(head := file.read(8)) == 8:
            length, name = struct.unpack(">I4s", head)
            if name in (b"IDAT", b"IEND"):
                break
            if name in (b"acTL", b"iCCP", b"sRGB"):
                found[{b"acTL": "animated", b"iCCP": "iccp", b"sRGB": "srgb"}[name]] = True
            data = (
                file.read(length) if name in (b"cICP", b"gAMA", b"cHRM") and length <= 32 else b""
            )
            if name == b"cICP" and len(data) == 4:
                found["cicp"] = (data[0], data[1])
            elif name == b"gAMA" and len(data) == 4 and any(data):
                found["gamma"] = 100_000 / struct.unpack(">I", data)[0]
            elif name == b"cHRM" and len(data) == 32:
                values = [value / 100_000 for value in struct.unpack(">8I", data)]
                found["chromaticities"] = tuple(zip(values[::2], values[1::2], strict=True))
            # What was not read, and the checksum.
            file.seek(length - len(data) + 4, 1)
    return PngChunks(**found)


def tiff_tags(path: Path) -> dict[int, int]:
    """The tags of the first directory of a classic TIFF, each with its value field. {} if unreadable."""
    with path.open("rb") as file:
        head = file.read(8)
        order = {b"II*\0": "<", b"MM\0*": ">"}.get(head[:4])
        if order is None or len(head) < 8:
            return {}
        file.seek(struct.unpack(f"{order}I", head[4:])[0])
        count = file.read(2)
        if len(count) < 2:
            return {}
        entries = file.read(12 * struct.unpack(f"{order}H", count)[0])
    tags = {}
    for tag, kind, _, value in struct.iter_unpack(
        f"{order}HHI4s", entries[: len(entries) // 12 * 12]
    ):
        # A SHORT (3) sits in the first two bytes of the value field.
        tags[tag] = struct.unpack(
            f"{order}H" if kind == 3 else f"{order}I", value[: 2 if kind == 3 else 4]
        )[0]
    return tags
