"""The one list of formats, the limits and the choice of the output format."""

import pytest

from photos import formats

ISO = b"\0\0\0\x1cftyp"


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\xff\xd8\xff\xe0", "jpeg"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"II*\0\x08\0\0\0", "tiff"),
        (b"MM\0*\0\0\0\x08", "tiff"),
        (b"II+\0\x08\0\0\0", "tiff"),
        (b"RIFF\x10\0\0\0WEBPVP8 ", "webp"),
        (ISO + b"avif\0\0\0\0avifmif1", "avif"),
        (ISO + b"mif1\0\0\0\0mif1avif", "avif"),
        (ISO + b"heic\0\0\0\0mif1heic", "heic"),
        (ISO + b"mif1\0\0\0\0mif1heic", "heic"),
        (ISO + b"avis\0\0\0\0avisavif", "animation"),
        (ISO + b"msf1\0\0\0\0msf1hevc", "animation"),
        (ISO + b"crx \0\0\0\0crx isom", "raw"),
        (b"IIU\0\x18\0\0\0", "raw"),
        (b"IIRO\x08\0\0\0", "raw"),
        (b"FUJIFILMCCD-RAW 0201", "raw"),
        (b"GIF89a\x01\0", "gif"),
        (b"\xff\x0a\xfa\x1f", "jxl"),
        (b"\0\0\0\x0cJXL \r\n\x87\n", "jxl"),
        (ISO + b"isom\0\0\x02\0isomavc1", None),
        (b"<svg xmlns=", None),
        (b"", None),
    ],
)
def test_the_first_bytes_name_the_format(head: bytes, expected: str | None) -> None:
    assert formats.sniff(head) == expected


@pytest.mark.parametrize(
    ("source", "alpha", "wanted", "expected"),
    [
        ("jpeg", False, "same", "jpeg"),
        ("png", True, "same", "png"),
        ("tiff", True, "same", "tiff"),
        ("heic", False, "same", "jpeg"),
        ("webp", False, "same", "jpeg"),
        ("avif", False, "same", "jpeg"),
        ("heic", True, "same", "png"),
        ("webp", True, "same", "png"),
        ("avif", True, "same", "png"),
        ("jpeg", False, "tiff", "tiff"),
        ("heic", True, "tiff", "tiff"),
    ],
)
def test_output_format(source: str, alpha: bool, wanted: str, expected: str) -> None:
    assert formats.output_format(source, alpha=alpha, wanted=wanted) == expected


def test_transparency_is_never_flattened_into_a_jpeg() -> None:
    with pytest.raises(formats.Refused, match="transparency"):
        formats.output_format("png", alpha=True, wanted="jpeg")


def test_an_unknown_output_format_is_an_error() -> None:
    with pytest.raises(ValueError, match="webp"):
        formats.output_format("png", alpha=False, wanted="webp")


def test_a_result_over_400_mp_is_refused_with_the_size_that_works() -> None:
    with pytest.raises(formats.Refused, match=r"800 MP.*use 2x"):
        formats.check_result(8660, 5774, 4, "jpeg")


def test_a_result_that_no_size_fits_does_not_suggest_one() -> None:
    with pytest.raises(formats.Refused) as refused:
        formats.check_result(14000, 14000, 2, "png")
    assert "use 2x" not in str(refused.value)


def test_a_jpeg_side_over_65535_is_refused_and_png_is_not() -> None:
    with pytest.raises(formats.Refused, match="65535"):
        formats.check_result(40000, 100, 2, "jpeg")
    formats.check_result(40000, 100, 2, "png")


def test_every_listed_extension_is_told_apart() -> None:
    assert ".heic" in formats.PHOTO_EXTENSIONS
    assert ".jpg" in formats.PHOTO_EXTENSIONS
    assert not formats.PHOTO_EXTENSIONS & formats.REFUSED_EXTENSIONS
    assert {".dng", ".cr3", ".nef", ".arw", ".gif", ".jxl"} <= formats.REFUSED_EXTENSIONS
    assert set(formats.SUFFIXES) == {"jpeg", "png", "tiff"}
