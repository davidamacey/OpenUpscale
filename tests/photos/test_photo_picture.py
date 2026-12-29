"""Small pictures and areas for the browser: upright, sRGB, without metadata, as WebP."""

import io
from pathlib import Path

import make
import numpy as np
import pytest
from PIL import Image, ImageCms

from photos.formats import Refused
from photos.picture import picture


def shown(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    assert image.format == "WEBP"
    image.load()
    return image


@pytest.mark.parametrize("name", ["a.jpg", "a.heic"])
def test_an_area_is_cut_from_the_upright_picture_at_full_size(tmp_path: Path, name: str) -> None:
    path = make.oriented(tmp_path / name, 6)
    pixels = np.asarray(shown(picture(path, area=(4, 2, 40, 20))))
    assert pixels.shape == (20, 40, 3)
    assert np.abs(pixels.astype(int) - make.arrow()[2:22, 4:44].astype(int)).mean() < 3


def test_a_small_picture_fits_the_side_and_is_not_enlarged(tmp_path: Path) -> None:
    path = make.oriented(tmp_path / "a.png", 6)
    assert shown(picture(path, max_side=24)).size == (24, 16)
    assert shown(picture(path, max_side=500)).size == (48, 32)
    assert shown(picture(path, area=(0, 0, 40, 20), max_side=10)).size == (10, 5)


def test_an_area_outside_the_picture_is_an_error(tmp_path: Path) -> None:
    path = make.oriented(tmp_path / "a.png", 1)
    for area in ((0, 0, 49, 32), (-1, 0, 8, 8), (0, 30, 8, 8), (0, 0, 0, 8)):
        with pytest.raises(ValueError, match="area"):
            picture(path, area=area)


def test_colours_are_converted_to_srgb(tmp_path: Path) -> None:
    profile = make.builtin("p3")
    path = make.tagged(tmp_path / "a.png", make.patches(), profile)
    expected = ImageCms.profileToProfile(
        Image.fromarray(make.patches()),
        ImageCms.ImageCmsProfile(io.BytesIO(profile)),
        ImageCms.createProfile("sRGB"),
        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
    )
    image = shown(picture(path))
    assert "icc_profile" not in image.info
    pixels = np.asarray(image).astype(int)
    assert np.abs(pixels - np.asarray(expected)).max() <= 3
    assert np.abs(pixels - make.patches()).max() > 10


def test_nothing_of_the_metadata_goes_to_the_browser(tmp_path: Path) -> None:
    data = picture(make.camera_jpeg(tmp_path / "a.jpg"))
    assert b"EXIF" not in data and b"XMP " not in data and b"ICCP" not in data
    assert b"Town" not in data


def test_the_picture_is_lossless_unless_asked(tmp_path: Path) -> None:
    noise = np.random.default_rng(1).integers(0, 256, (64, 64, 3), np.uint8)
    path = make.tagged(tmp_path / "a.png", noise, None)
    assert np.array_equal(np.asarray(shown(picture(path))), noise)
    assert not np.array_equal(np.asarray(shown(picture(path, lossless=False))), noise)


def test_16_bits_and_grey_become_8_bits(tmp_path: Path) -> None:
    for channels in (1, 3):
        image = shown(picture(make.ramp16(tmp_path / f"{channels}.png", channels)))
        pixels = np.asarray(image.convert("RGB"))
        assert pixels.dtype == np.uint8
        assert pixels[0, 0, 0] == 0 and pixels[-1, -1, 0] == 255


def test_transparency_stays(tmp_path: Path) -> None:
    image = shown(picture(make.disc_on_black(tmp_path / "a.png"), max_side=32))
    assert image.mode == "RGBA"
    alpha = np.asarray(image)[:, :, 3]
    assert alpha[0, 0] == 0 and alpha[16, 16] == 255
    # Premultiplied while it is resized: no dark edge around the disc.
    assert np.asarray(image)[:, :, 0][alpha > 100].min() > 180


def test_a_side_that_webp_cannot_hold_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "a.png"
    Image.new("RGB", (17_000, 8)).save(path)
    with pytest.raises(ValueError, match="16383"):
        picture(path)
    assert shown(picture(path, max_side=1000)).width == 1000


def test_a_file_that_is_not_taken_is_refused(tmp_path: Path) -> None:
    with pytest.raises(Refused):
        picture(make.half_jpeg(tmp_path / "a.jpg"))


def test_16_bits_with_transparency_keep_both(tmp_path: Path) -> None:
    import pyvips

    pixels = np.full((8, 8, 4), 40_000, np.uint16)
    pixels[:, 4:, 3] = 0
    path = tmp_path / "a.png"
    image = pyvips.Image.new_from_memory(np.ascontiguousarray(pixels).data, 8, 8, 4, "ushort")
    image.copy(interpretation="rgb16").write_to_file(str(path))
    out = np.asarray(shown(picture(path)))
    assert out[0, 0].tolist() == [156, 156, 156, 156]
    assert out[0, 7, 3] == 0
