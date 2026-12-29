"""What a picture's colour description says, and what has to be done about it.

RGB values are kept, with their ICC profile. Converted to sRGB are: a linear profile, CMYK, Lab, and
colour given as numbers that no profile of the result could say (docs/design/image_upscaling_plan.md,
section 3).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from photos.formats import Refused
from photos.libvips import pyvips
from photos.profiles import BT709, D65, P3, grey_profile, matrix_profile

# ITU-T H.273, as in PNG cICP and HEIF nclx. 16 is PQ and 18 is HLG.
HDR_TRANSFERS = (16, 18)
SDR_TRANSFERS = (1, 2, 4, 6, 8, 13, 14, 15)
BT709_PRIMARIES = (1, 2, 5, 6)  # BT.709, not said, and BT.601, whose primaries are next to them
P3_PRIMARIES = 12
LINEAR_TRANSFER = 8
_PROFILE = "icc-profile-data"
# The colour bands, their profile, and what was done to them.
Settled = tuple[pyvips.Image, bytes | None, tuple[str, ...]]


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


def settle(image: pyvips.Image, kind: str, tags: ColourTags) -> Settled:
    """The colour bands of an upright picture as they go to the model, their profile, and what was done."""
    if kind == "cmyk":
        profile = tags.icc if _space(tags.icc) == b"CMYK" else None
        return (*_to_srgb(image, profile, "cmyk"), ("converted from CMYK to sRGB",))
    if kind == "lab":
        note = ("converted from Lab to sRGB",)
        if _space(tags.icc) == b"Lab ":
            return (*_to_srgb(image, tags.icc), note)
        return image.colourspace("rgb16"), None, note
    if tags.icc:
        return _with_profile(image, tags.icc)
    if tags.cicp:
        return _with_cicp(image, *tags.cicp)
    return _with_png_numbers(image, tags)


def _with_profile(image: pyvips.Image, profile: bytes) -> Settled:
    if _space(profile) != (b"GRAY" if image.bands == 1 else b"RGB "):
        return image, None, ("its colour profile is of another colour space and was left out",)
    if _is_linear(profile, image.bands):
        return (*_converted(image, profile), ("converted to sRGB from a linear profile",))
    return image, profile, ()


def _with_cicp(image: pyvips.Image, primaries: int, transfer: int) -> Settled:
    """refuse_unsupported() has let only BT.709, P3 and their SDR transfers through."""
    if transfer == LINEAR_TRANSFER:
        colours = P3 if primaries == P3_PRIMARIES else BT709
        profile = grey_profile(1.0) if image.bands == 1 else matrix_profile(colours, gamma=1.0)
        return (*_converted(image, profile), ("converted to sRGB from linear values",))
    if primaries == P3_PRIMARIES and image.bands == 3:
        return image, pyvips.Image.profile_load("p3"), ()
    return image, None, ()


def _with_png_numbers(image: pyvips.Image, tags: ColourTags) -> Settled:
    """gAMA and cHRM. The usual values describe sRGB closely enough to change nothing."""
    gamma = tags.gamma or 2.2
    points = tags.chromaticities if image.bands == 3 else None
    if points and any(y <= 0 for _, y in points):
        points = None
    usual = points is None or all(
        abs(have - want) < 0.005
        for point, standard in zip(points, (D65, *BT709), strict=True)
        for have, want in zip(point, standard, strict=True)
    )
    if usual and 2.0 <= gamma <= 2.4:
        return image, None, ()
    white, *primaries = points or (D65, *BT709)
    if image.bands == 1:
        profile = grey_profile(gamma)
    else:
        profile = matrix_profile(tuple(primaries), gamma=gamma, white=white)
    return (*_converted(image, profile), ("converted to sRGB from the PNG's gamma and primaries",))


def _converted(image: pyvips.Image, profile: bytes) -> tuple[pyvips.Image, bytes | None]:
    """To sRGB. A grey picture stays one channel, and untagged."""
    out, srgb = _to_srgb(image, profile)
    if image.bands == 1:
        return out.extract_band(0).copy(interpretation="grey16"), None
    return out, srgb


def _to_srgb(
    image: pyvips.Image, profile: bytes | None, fallback: str = "srgb"
) -> tuple[pyvips.Image, bytes]:
    """With lcms2, relative colorimetric, in 16 bits (libvips icc_transform)."""
    image = image.copy()
    if profile:
        image.set_type(pyvips.GValue.blob_type, _PROFILE, profile)
    out = image.icc_transform(
        "srgb", embedded=profile is not None, input_profile=fallback, intent="relative", depth=16
    )
    return out, out.get(_PROFILE)


def _space(profile: bytes | None) -> bytes:
    """The colour space field of an ICC header."""
    return profile[16:20] if profile else b""


def _is_linear(profile: bytes, bands: int) -> bool:
    """Whether a middle grey comes out far lighter in sRGB than it went in."""
    interpretation = "b-w" if bands == 1 else "srgb"
    probe = pyvips.Image.new_from_memory(bytes([128] * bands), 1, 1, bands, "uchar")
    out, _ = _to_srgb(probe.copy(interpretation=interpretation), profile)
    return out(0, 0)[0] / 257 > 160
