"""What the header of a picture says, or why the picture is refused. Nothing is decoded here."""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

from photos import heif
from photos.colour import ColourTags, refuse_unsupported
from photos.containers import PngChunks, png_chunks, tiff_tags
from photos.formats import (
    HEAD_BYTES,
    MAX_SOURCE_BYTES,
    MAX_SOURCE_PIXELS,
    RAW_EXTENSIONS,
    Refused,
    sniff,
)
from photos.libvips import load, pyvips

_RAW = "RAW pictures are not developed here: export it as TIFF or JPEG first"
# TIFF tags: NewSubfileType, SubIFDs, DNGVersion.
_REDUCED, _SUB_IFDS, _DNG_VERSION = 254, 330, 50706
_KINDS = {"b-w": "grey", "grey16": "grey", "srgb": "rgb", "rgb": "rgb", "rgb16": "rgb",
          "cmyk": "cmyk", "lab": "lab", "labs": "lab", "labq": "lab"}  # fmt: skip
# Marks in the XMP of extras that are not carried into the result.
_EXTRAS = (
    ((b"hdr-gain-map", b"HDRGainMap"), "the HDR gain map was left out"),
    ((b"MotionPhoto", b"MicroVideo"), "the video of the motion photo was left out"),
    ((b"photos/1.0/depthmap",), "the depth map was left out"),
)


@dataclass(frozen=True)
class Facts:
    format: str  # a key of formats.EXTENSIONS, from the content
    width: int  # of the upright picture
    height: int
    depth: int  # 8 or 16
    channels: int  # colour channels of the upright array: 1 or 3
    kind: str  # rgb, grey, cmyk or lab, as stored
    alpha: bool
    orientation: int  # the EXIF value still to be applied
    colour: ColourTags
    notes: tuple[str, ...]  # what will be left out


def inspect(
    path: Path, *, max_pixels: int = MAX_SOURCE_PIXELS, max_bytes: int = MAX_SOURCE_BYTES
) -> Facts:
    """Read the header of `path`.

    Raises:
        Refused: the file is not a picture that is taken; the message says why.
    """
    try:
        format_ = _format(path, max_bytes)
        facts = _facts(path, format_)
    except OSError as error:
        raise Refused(f"it cannot be read: {error.strerror or error}") from error
    except pyvips.Error as error:
        raise Refused(f"it is damaged: {error.detail.strip() or error.message}") from error
    pixels = facts.width * facts.height
    if pixels > max_pixels:
        raise Refused(f"it has {pixels / 1e6:.0f} MP, over the limit of {max_pixels / 1e6:.0f} MP")
    refuse_unsupported(facts.colour)
    return facts


def _format(path: Path, max_bytes: int) -> str:
    """The format by the first bytes, with every refusal that needs no more than them."""
    status = path.stat()
    if not stat.S_ISREG(status.st_mode):
        raise Refused("it is not a file")
    if status.st_size == 0:
        raise Refused("it is empty")
    if status.st_size > max_bytes:
        raise Refused(f"it is over {max_bytes / 1e9:.0f} GB")
    with path.open("rb") as file:
        head = file.read(HEAD_BYTES)
    found = sniff(head)
    raw_name = path.suffix.lower() in RAW_EXTENSIONS
    if found == "raw" or (raw_name and found in (None, "tiff")):
        raise Refused(_RAW)
    if found == "tiff":
        _refuse_raw_tiff(path, head)
    if found == "gif":
        raise Refused("GIF is not taken: save the picture as PNG")
    if found == "jxl":
        raise Refused("JPEG XL is not taken: save the picture as PNG or TIFF")
    if found == "animation":
        raise Refused("it is an animation or a burst, not one picture")
    if found is None:
        raise Refused("it is not a picture: only JPEG, PNG, TIFF, WebP, AVIF and HEIC are taken")
    return found


def _refuse_raw_tiff(path: Path, head: bytes) -> None:
    """Most RAW files are TIFFs: a DNG says so, and others show a preview first and hide the rest."""
    tags = tiff_tags(path)
    preview_first = tags.get(_REDUCED) == 1 and _SUB_IFDS in tags
    if _DNG_VERSION in tags or preview_first or head[8:10] == b"CR":
        raise Refused(_RAW)


def _facts(path: Path, format_: str) -> Facts:
    if format_ == "heic":
        return _heic_facts(path)
    png = png_chunks(path) if format_ == "png" else None
    if png and png.animated:
        raise Refused("it is an animated PNG, not one picture")
    image = load(str(path), format_)
    fields = image.get_fields()
    pages = image.get("n-pages") if "n-pages" in fields else 1
    if pages > 1:
        what = "an animation" if format_ == "webp" else "several pages or pictures"
        raise Refused(f"it has {what} in one file, not one picture")
    kind = _KINDS.get(image.interpretation)
    # libvips gives Lab as numbers of its own (labq, labs), which are turned into sRGB.
    if image.format not in ("uchar", "ushort") and kind != "lab":
        raise Refused(f"only pictures of 8 or 16 bits are taken, not {image.format} values")
    if kind is None:
        raise Refused(f"its colour layout is not supported ({image.interpretation})")
    if kind == "lab" and image.coding == "none" and image.bands > 3:
        raise Refused("a Lab picture with transparency is not supported")
    orientation = image.get("orientation") if "orientation" in fields else 1
    turned = orientation in (5, 6, 7, 8)
    return Facts(
        format=format_,
        width=image.height if turned else image.width,
        height=image.width if turned else image.height,
        depth=16 if image.format == "ushort" or kind == "lab" else 8,
        channels=1 if kind == "grey" else 3,
        kind=kind,
        alpha=kind != "lab" and image.hasalpha(),
        orientation=orientation,
        colour=_colour_tags(path, format_, image, png),
        notes=_left_out(image.get("xmp-data") if "xmp-data" in fields else b""),
    )


def _heic_facts(path: Path) -> Facts:
    header = heif.header(path)
    if header.pictures > 1:
        raise Refused("it has several pictures in one file, not one picture")
    return Facts(
        format="heic",
        width=header.width,
        height=header.height,
        depth=header.depth,
        channels=header.channels,
        kind="grey" if header.channels == 1 else "rgb",
        alpha=header.alpha,
        orientation=1,
        colour=ColourTags(icc=header.icc) if header.icc else ColourTags(cicp=header.cicp),
        notes=header.notes,
    )


def _colour_tags(
    path: Path, format_: str, image: pyvips.Image, png: PngChunks | None
) -> ColourTags:
    icc = image.get("icc-profile-data") if "icc-profile-data" in image.get_fields() else None
    if png is not None:
        # PNG's own order: cICP, iCCP, sRGB, then gAMA and cHRM.
        if png.cicp:
            return ColourTags(cicp=png.cicp)
        if icc or png.srgb:
            return ColourTags(icc=icc)
        return ColourTags(gamma=png.gamma, chromaticities=png.chromaticities)
    if format_ == "avif" and not icc:
        # libvips does not report the nclx numbers.
        return ColourTags(cicp=heif.header(path).cicp)
    return ColourTags(icc=icc)


def _left_out(xmp: bytes) -> tuple[str, ...]:
    return tuple(note for marks, note in _EXTRAS if any(mark in xmp for mark in marks))
