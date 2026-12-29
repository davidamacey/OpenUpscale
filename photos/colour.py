"""What a picture's colour description says, and what has to be done about it.

RGB values are kept, with their ICC profile. Converted to sRGB are: a linear profile, CMYK, Lab, and
colour given as numbers that no profile of the result could say (docs/design/image_upscaling_plan.md,
section 3).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from photos.formats import Refused

# ITU-T H.273, as in PNG cICP and HEIF nclx. 16 is PQ and 18 is HLG.
HDR_TRANSFERS = (16, 18)
SDR_TRANSFERS = (1, 2, 4, 6, 8, 13, 14, 15)
BT709_PRIMARIES = (1, 2, 5, 6)  # BT.709, not said, and BT.601, whose primaries are next to them
P3_PRIMARIES = 12


@dataclass(frozen=True)
class ColourTags:
    """The one description of the file that counts; inspect.py picks it by the format's own order."""

    icc: bytes | None = None
    cicp: tuple[int, int] | None = None  # primaries, transfer function
    gamma: float | None = None
    chromaticities: tuple[tuple[float, float], ...] | None = None  # white, red, green, blue


def profile_cicp(profile: bytes) -> tuple[int, int] | None:
    """The `cicp` tag of an ICC 4.4 profile, which is how a profile says PQ or HLG."""
    if len(profile) < 132:
        return None
    count = min(struct.unpack_from(">I", profile, 128)[0], (len(profile) - 132) // 12)
    for index in range(count):
        name, offset, _ = struct.unpack_from(">4sII", profile, 132 + 12 * index)
        if name == b"cicp" and offset + 10 <= len(profile):
            return profile[offset + 8], profile[offset + 9]
    return None


def refuse_unsupported(tags: ColourTags) -> None:
    """Refuse HDR, and colour numbers that cannot be turned into a profile."""
    numbers = tags.cicp or (profile_cicp(tags.icc) if tags.icc else None)
    if numbers and numbers[1] in HDR_TRANSFERS:
        raise Refused(
            "it is an HDR picture (PQ or HLG), and only standard dynamic range is upscaled"
        )
    if tags.cicp:
        primaries, transfer = tags.cicp
        if primaries not in (*BT709_PRIMARIES, P3_PRIMARIES) or transfer not in SDR_TRANSFERS:
            raise Refused(
                f"its colour space is given only as numbers that are not supported "
                f"(primaries {primaries}, transfer {transfer})"
            )
