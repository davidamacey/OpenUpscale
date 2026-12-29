"""What the header of a picture says, and the reason for a refusal."""

import struct
from pathlib import Path

import make
import numpy as np
import pytest
from PIL import Image

from photos.formats import Refused
from photos.inspect import inspect


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif", ".webp", ".heic"])
def test_the_size_is_that_of_the_upright_picture(tmp_path: Path, suffix: str) -> None:
    facts = inspect(make.oriented(tmp_path / f"a{suffix}", 6))
    assert (facts.width, facts.height) == (48, 32)


def test_the_content_names_the_format_not_the_name(tmp_path: Path) -> None:
    wrong = tmp_path / "really_a_png.jpg"
    Image.new("RGB", (8, 8)).save(wrong, "PNG")
    facts = inspect(wrong)
    assert facts.format == "png"
    assert (facts.depth, facts.channels, facts.kind, facts.alpha) == (8, 3, "rgb", False)


def test_depth_grey_and_alpha_are_read_from_the_header(tmp_path: Path) -> None:
    grey = inspect(make.ramp16(tmp_path / "g.png", 1))
    assert (grey.depth, grey.channels, grey.kind) == (16, 1, "grey")
    disc = inspect(make.disc_on_black(tmp_path / "d.png"))
    assert (disc.channels, disc.alpha) == (3, True)
    cmyk = inspect(make.cmyk_jpeg(tmp_path / "c.jpg"))
    assert (cmyk.channels, cmyk.kind) == (3, "cmyk")


@pytest.mark.parametrize("name", ["a.webp", "a.png", "a.gif", "a.tif", "a.heic"])
def test_several_pictures_in_one_file_are_refused_by_name(tmp_path: Path, name: str) -> None:
    with pytest.raises(Refused, match="animat|several|GIF"):
        inspect(make.several(tmp_path / name))


@pytest.mark.parametrize("name", ["photo.dng", "photo.nef", "photo.arw", "photo.cr2"])
def test_a_raw_name_on_a_tiff_is_refused_as_raw(tmp_path: Path, name: str) -> None:
    Image.new("RGB", (8, 8)).save(tmp_path / name, "TIFF")
    with pytest.raises(Refused, match="export it as TIFF or JPEG"):
        inspect(tmp_path / name)


def test_a_dng_named_tif_is_refused_as_raw(tmp_path: Path) -> None:
    path = tmp_path / "secretly_raw.tif"
    Image.new("RGB", (8, 8)).save(path, tiffinfo={50706: b"\x01\x04\x00\x00"})
    with pytest.raises(Refused, match="RAW"):
        inspect(path)


def test_a_maker_raw_container_is_refused_as_raw(tmp_path: Path) -> None:
    path = tmp_path / "clip.jpg"
    path.write_bytes(b"\0\0\0\x18ftypcrx \0\0\0\x01crx isom" + bytes(64))
    with pytest.raises(Refused, match="RAW"):
        inspect(path)


def test_jpeg_xl_is_refused_by_name(tmp_path: Path) -> None:
    (tmp_path / "a.jxl").write_bytes(b"\xff\x0a\xfa\x1f" + bytes(32))
    with pytest.raises(Refused, match="JPEG XL"):
        inspect(tmp_path / "a.jxl")


@pytest.mark.parametrize(("primaries", "transfer"), [(9, 16), (9, 18)])
def test_hdr_is_refused(tmp_path: Path, primaries: int, transfer: int) -> None:
    for path in (
        make.png_with(tmp_path / "a.png", make.cicp(primaries, transfer)),
        make.heic_nclx(tmp_path / "a.heic", primaries, transfer),
    ):
        with pytest.raises(Refused, match="HDR"):
            inspect(path)


def test_floating_point_tiff_is_refused(tmp_path: Path) -> None:
    Image.fromarray(np.zeros((8, 8), np.float32)).save(tmp_path / "f.tif")
    with pytest.raises(Refused, match="8 or 16 bits"):
        inspect(tmp_path / "f.tif")


def test_colour_given_as_numbers_that_are_not_known_is_refused(tmp_path: Path) -> None:
    with pytest.raises(Refused, match="colour"):
        inspect(make.png_with(tmp_path / "a.png", make.cicp(22, 13)))


@pytest.mark.parametrize(
    "content", [b"", b"just some text\n", b"<svg xmlns='http://www.w3.org/2000/svg'/>"]
)
def test_what_is_not_a_picture_is_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "a.jpg"
    path.write_bytes(content)
    with pytest.raises(Refused, match="not a picture|empty"):
        inspect(path)


def test_a_missing_file_a_folder_and_a_name_too_long_are_refused(tmp_path: Path) -> None:
    for path in (tmp_path / "gone.jpg", tmp_path, tmp_path / ("x" * 300 + ".jpg")):
        with pytest.raises(Refused):
            inspect(path)


def test_a_huge_picture_is_refused_from_its_header(tmp_path: Path) -> None:
    with pytest.raises(Refused, match="200 MP"):
        inspect(make.huge_header(tmp_path / "huge.jpg"))


def test_a_file_over_the_byte_limit_is_refused(tmp_path: Path) -> None:
    path = make.oriented(tmp_path / "a.jpg", 1)
    with path.open("r+b") as file:
        file.truncate(1_000_000_001)
    with pytest.raises(Refused, match="1 GB"):
        inspect(path)


def test_a_damaged_header_is_refused_not_raised_as_something_else(tmp_path: Path) -> None:
    for name, head in (
        ("a.png", b"\x89PNG\r\n\x1a\n"),
        ("a.jpg", b"\xff\xd8\xff"),
        ("a.tif", b"II*\0"),
    ):
        (tmp_path / name).write_bytes(head + struct.pack(">I", 0xFFFFFFFF) * 4)
        with pytest.raises(Refused):
            inspect(tmp_path / name)


def test_libvips_opens_only_the_five_kinds_of_file(tmp_path: Path) -> None:
    from photos.libvips import pyvips

    path = tmp_path / "a.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>')
    with pytest.raises(pyvips.Error):
        pyvips.Image.new_from_file(str(path))
