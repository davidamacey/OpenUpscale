"""ICC profiles made from numbers: primaries, white point and a gamma.

For colour that a PNG (gAMA, cHRM, cICP) or HEIF (nclx) gives as numbers, so that lcms2 can convert it.
lcms2 has cmsCreateRGBProfile for this, but neither pyvips nor Pillow passes it on.
Layout: ICC.1 (https://www.color.org/specification/ICC.1-2022-05.pdf), written as version 2.4.
"""

from __future__ import annotations

import struct

import numpy as np

BT709 = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
P3 = ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060))
D65 = (0.3127, 0.3290)
_D50 = np.array((0.9642, 1.0, 0.8249))  # the profile connection space
_BRADFORD = np.array(
    ((0.8951, 0.2664, -0.1614), (-0.7502, 1.7135, 0.0367), (0.0389, -0.0685, 1.0296))
)


def matrix_profile(primaries: tuple, *, gamma: float, white: tuple = D65) -> bytes:
    """An RGB profile. `gamma` is the decoding exponent; 1 is linear."""
    colorants = np.array([_xyz(point) for point in primaries]).T
    colorants = colorants * np.linalg.solve(colorants, _xyz(white))
    # Bradford adaptation of the colorants from the white point to D50.
    scale = (_BRADFORD @ _D50) / (_BRADFORD @ _xyz(white))
    adapted = np.linalg.inv(_BRADFORD) @ np.diag(scale) @ _BRADFORD @ colorants
    curve = _curve(gamma)
    tags = [
        (name, _xyz_type(column))
        for name, column in zip((b"rXYZ", b"gXYZ", b"bXYZ"), adapted.T, strict=True)
    ]
    tags += [(name, curve) for name in (b"rTRC", b"gTRC", b"bTRC")]
    return _profile(b"RGB ", tags)


def grey_profile(gamma: float) -> bytes:
    return _profile(b"GRAY", [(b"kTRC", _curve(gamma))])


def _xyz(point: tuple) -> np.ndarray:
    x, y = point
    return np.array((x / y, 1.0, (1 - x - y) / y))


def _fixed(value: float) -> bytes:
    return struct.pack(">i", round(value * 65536))


def _xyz_type(values: np.ndarray) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(_fixed(value) for value in values)


def _curve(gamma: float) -> bytes:
    # One entry is a gamma in 8.8 fixed point.
    return b"curv\0\0\0\0" + struct.pack(">IH", 1, round(gamma * 256))


def _profile(space: bytes, tags: list[tuple[bytes, bytes]]) -> bytes:
    text = b"OpenUpscale\0"
    description = b"desc\0\0\0\0" + struct.pack(">I", len(text)) + text + bytes(4 + 4 + 2 + 1 + 67)
    tags = [
        (b"desc", description),
        (b"cprt", b"text\0\0\0\0CC0\0"),
        (b"wtpt", _xyz_type(_D50)),
        *tags,
    ]
    table, body = b"", b""
    start = 128 + 4 + 12 * len(tags)
    for name, data in tags:
        table += struct.pack(">4sII", name, start + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    header = struct.pack(
        ">I4sI4s4s4s12s4s", start + len(body), b"", 0x02400000, b"mntr", space, b"XYZ ",
        struct.pack(">6H", 2026, 1, 1, 0, 0, 0), b"acsp",
    )  # fmt: skip
    header += bytes(28) + b"".join(_fixed(value) for value in _D50)
    return header + bytes(128 - len(header)) + struct.pack(">I", len(tags)) + table + body
