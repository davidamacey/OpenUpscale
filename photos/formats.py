"""Which pictures are taken and written, and how large: the one list for the command line, backend and frontend.

Needs no library, so anything may import it.
"""

from __future__ import annotations

EXTENSIONS = {
    "jpeg": (".jpg", ".jpeg", ".jpe", ".jfif"),
    "png": (".png",),
    "tiff": (".tif", ".tiff"),
    "webp": (".webp",),
    "avif": (".avif",),
    "heic": (".heic", ".heif", ".hif"),
}
PHOTO_EXTENSIONS = frozenset(suffix for suffixes in EXTENSIONS.values() for suffix in suffixes)
RAW_EXTENSIONS = frozenset(
    (".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".raf", ".orf", ".rw2", ".pef", ".srw")
)
# Listed in a folder like a photo, so that the refusal names them instead of leaving them out.
REFUSED_EXTENSIONS = RAW_EXTENSIONS | {".gif", ".jxl"}
RAW_REASON = "RAW pictures are not developed here: export it as TIFF or JPEG first"
GIF_REASON = "GIF is not taken: save the picture as PNG"
JXL_REASON = "JPEG XL is not taken: save the picture as PNG or TIFF"
# What is written, and the extension of each.
SUFFIXES = {"jpeg": ".jpg", "png": ".png", "tiff": ".tif"}
OUTPUT_FORMATS = ("same", *SUFFIXES)

MAX_SOURCE_PIXELS = 200_000_000
MAX_SOURCE_BYTES = 1_000_000_000
MAX_RESULT_PIXELS = 400_000_000
MAX_JPEG_SIDE = 65_535
DEFAULT_PHOTO_ENGINE = "x4plus"

# How many first bytes sniff() is given.
HEAD_BYTES = 64


class Refused(Exception):
    """A picture that is not taken. The message is the reason, for the user."""


def refused_by_name(suffix: str) -> str | None:
    """Why no file with this extension is taken, so that it need not be opened."""
    suffix = suffix.lower()
    if suffix in RAW_EXTENSIONS:
        return RAW_REASON
    return {".gif": GIF_REASON, ".jxl": JXL_REASON}.get(suffix)


def sniff(head: bytes) -> str | None:
    """What the first bytes say a file is: a key of EXTENSIONS, "raw", "gif", "jxl", "animation" or None."""
    starts = (
        (b"\xff\xd8\xff", "jpeg"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"II*\0", "tiff"),
        (b"MM\0*", "tiff"),
        (b"II+\0", "tiff"),
        (b"MM\0+", "tiff"),
        (b"IIU\0", "raw"),
        (b"IIRO", "raw"),
        (b"IIRS", "raw"),
        (b"MMOR", "raw"),
        (b"FUJIFILMCCD-RAW", "raw"),
        (b"GIF87a", "gif"),
        (b"GIF89a", "gif"),
        (b"\xff\x0a", "jxl"),
        (b"\0\0\0\x0cJXL \r\n\x87\n", "jxl"),
    )
    for start, name in starts:
        if head.startswith(start):
            return name
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        return _sniff_brands(head)
    return None


def _sniff_brands(head: bytes) -> str | None:
    """The `ftyp` box: the major brand, then four bytes of version, then the compatible brands."""
    size = int.from_bytes(head[:4], "big")
    major = head[8:12]
    compatible = {head[at : at + 4] for at in range(16, min(size, len(head)), 4)}
    if major == b"crx ":
        return "raw"
    if major in (b"avis", b"msf1", b"hevc", b"hevx"):
        return "animation"
    if major == b"avif" or (major == b"mif1" and b"avif" in compatible):
        return "avif"
    if major in (b"heic", b"heix", b"heim", b"heis", b"mif1"):
        return "heic"
    return None


def output_format(source: str, *, alpha: bool, wanted: str = "same") -> str:
    """The format a result is written in. JPEG, PNG and TIFF are kept; the others become JPEG or PNG."""
    if wanted not in OUTPUT_FORMATS:
        raise ValueError(f"unknown output format: {wanted}")
    if wanted == "same":
        if source in SUFFIXES:
            return source
        return "png" if alpha else "jpeg"
    if wanted == "jpeg" and alpha:
        raise Refused("it has transparency, which a JPEG cannot hold: choose PNG or TIFF")
    return wanted


def check_result(width: int, height: int, scale: int, output: str) -> None:
    """Refuse a result that would be too large, before anything is decoded."""
    reason = _too_large(width * scale, height * scale, output)
    if reason is None:
        return
    if scale > 2 and _too_large(width * 2, height * 2, output) is None:
        reason += ": use 2x"
    raise Refused(reason)


def _too_large(width: int, height: int, output: str) -> str | None:
    if width * height > MAX_RESULT_PIXELS:
        return (
            f"the result would be {width * height / 1e6:.0f} MP, "
            f"over the limit of {MAX_RESULT_PIXELS / 1e6:.0f} MP"
        )
    if output == "jpeg" and max(width, height) > MAX_JPEG_SIDE:
        return f"the result would have a side over {MAX_JPEG_SIDE} pixels, more than a JPEG holds"
    return None
