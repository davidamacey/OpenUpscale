"""A result is read back: size, profile, orientation, not black, colours as in the source."""

from dataclasses import replace
from pathlib import Path

import make
import numpy as np
import pytest

from photos import metadata, write
from photos.check import CheckFailed, check
from photos.profiles import grey_profile
from photos.read import Photo, read

DONE = metadata.Enhancement(model="x4plus", scale=2, version="0.3.0")


def doubled(picture: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(picture, 2, axis=0), 2, axis=1)


def enlarged(photo: Photo) -> Photo:
    """A perfect stand-in for a model: every pixel twice."""
    alpha = None if photo.alpha is None else doubled(photo.alpha)
    return replace(photo, pixels=doubled(photo.pixels), alpha=alpha)


def smooth() -> np.ndarray:
    """A soft gradient, 160 x 128."""
    y, x = np.mgrid[:128, :160]
    return np.stack((x + 40, y + 60, (x + y) // 2 + 30), axis=2).astype(np.uint8)


def saved(tmp_path: Path, photo: Photo, suffix: str = ".png") -> Path:
    return write.write(photo, tmp_path / f"out{suffix}")


@pytest.mark.parametrize(
    ("name", "suffix"),
    [
        ("camera", ".jpg"),
        ("heic", ".jpg"),
        ("cmyk", ".jpg"),
        ("ramp", ".png"),
        ("grey_ramp", ".tif"),
        ("disc", ".png"),
        ("p3", ".jpg"),
        ("linear", ".png"),
        ("grey_profile", ".jpg"),
    ],
)
def test_the_whole_way_of_a_good_photo_passes(tmp_path: Path, name: str, suffix: str) -> None:
    linear = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
    source = {
        "camera": lambda: make.camera_jpeg(tmp_path / "in.jpg"),
        "heic": lambda: make.oriented(tmp_path / "in.heic", 6),
        "cmyk": lambda: make.cmyk_jpeg(tmp_path / "in.jpg"),
        "ramp": lambda: make.ramp16(tmp_path / "in.png", 3),
        "grey_ramp": lambda: make.ramp16(tmp_path / "in.tif", 1),
        "disc": lambda: make.disc_on_black(tmp_path / "in.png"),
        "p3": lambda: make.tagged(tmp_path / "in.png", smooth(), make.builtin("p3")),
        "linear": lambda: make.tagged(
            tmp_path / "in.png", smooth(), make.matrix_profile(linear, 1.0)
        ),
        "grey_profile": lambda: make.tagged(
            tmp_path / "in.png", smooth()[:, :, 0], grey_profile(1.8)
        ),
    }[name]()
    photo = read(source)
    result = saved(tmp_path, enlarged(photo), suffix)
    size = (photo.pixels.shape[1] * 2, photo.pixels.shape[0] * 2)
    metadata.transfer(source, result, size=size, done=DONE)
    mean, worst = check(result, photo, 2)
    assert mean <= 1 and worst <= 3


def photo_of(pixels: np.ndarray, profile: bytes | None = None) -> Photo:
    return Photo(pixels, None, profile, ())


def test_another_size_fails(tmp_path: Path) -> None:
    result = saved(tmp_path, photo_of(doubled(smooth())[:-1]))
    with pytest.raises(CheckFailed, match="size"):
        check(result, photo_of(smooth()), 2)


@pytest.mark.parametrize("kept", [None, "adobe"])
def test_a_lost_or_changed_profile_fails(tmp_path: Path, kept: str | None) -> None:
    other = make.matrix_profile(make.ADOBE_RGB, make.ADOBE_GAMMA) if kept else None
    result = saved(tmp_path, photo_of(doubled(smooth()), other))
    with pytest.raises(CheckFailed, match="profile"):
        check(result, photo_of(smooth(), make.builtin("p3")), 2)


def test_an_orientation_left_behind_fails(tmp_path: Path) -> None:
    result = saved(tmp_path, photo_of(doubled(smooth())), ".jpg")
    make.exiftool(result, "-Orientation=6")
    with pytest.raises(CheckFailed, match="orientation|size"):
        check(result, photo_of(smooth()), 2)
    half_turn = saved(tmp_path, photo_of(doubled(smooth())), ".jpg")
    make.exiftool(half_turn, "-Orientation=3")
    with pytest.raises(CheckFailed, match="orientation"):
        check(half_turn, photo_of(smooth()), 2)


def test_a_black_result_fails_as_black(tmp_path: Path) -> None:
    result = saved(tmp_path, photo_of(np.zeros_like(doubled(smooth()))))
    with pytest.raises(CheckFailed, match="black"):
        check(result, photo_of(smooth()), 2)


def test_a_black_photo_may_stay_black(tmp_path: Path) -> None:
    black = np.zeros((32, 32, 3), np.uint8)
    assert check(saved(tmp_path, photo_of(doubled(black))), photo_of(black), 2) == (0, 0)


def test_a_tint_over_the_whole_picture_fails(tmp_path: Path) -> None:
    tinted = doubled(smooth()).astype(int) + (8, 0, 0)
    result = saved(tmp_path, photo_of(np.clip(tinted, 0, 255).astype(np.uint8)))
    with pytest.raises(CheckFailed, match="colour"):
        check(result, photo_of(smooth()), 2)


def test_a_patch_of_wrong_colour_fails_though_the_mean_is_small(tmp_path: Path) -> None:
    picture = np.full((640, 640, 3), 128, np.uint8)
    patched = doubled(picture)
    patched[128:256, 128:256] = (150, 128, 128)  # 64 x 64 pixels of the source
    result = saved(tmp_path, photo_of(patched))
    with pytest.raises(CheckFailed, match="colour"):
        check(result, photo_of(picture), 2)


def test_fine_detail_is_not_a_drift(tmp_path: Path) -> None:
    noise = np.random.default_rng(1).integers(-20, 21, (256, 320, 1))
    detailed = np.clip(doubled(smooth()) + noise, 0, 255).astype(np.uint8)
    mean, worst = check(saved(tmp_path, photo_of(detailed)), photo_of(smooth()), 2)
    assert 0 < mean <= 1 and worst <= 3


def test_the_edge_counts_for_no_more_than_its_pixels(tmp_path: Path) -> None:
    """Two lines at the edge are not a square of 64 pixels, whatever the size of the photo is."""
    picture = np.full((138, 138, 3), 128, np.uint8)
    result = doubled(picture)
    result[:, -4:] = result[-4:] = 150
    _, worst = check(saved(tmp_path, photo_of(result)), photo_of(picture), 2)
    assert 0 < worst < 1.5


def test_a_wrong_colour_in_the_corner_fails(tmp_path: Path) -> None:
    picture = np.full((138, 138, 3), 128, np.uint8)
    result = doubled(picture)
    result[-128:, -128:] = (150, 128, 128)
    with pytest.raises(CheckFailed, match="worst block"):
        check(saved(tmp_path, photo_of(result)), photo_of(picture), 2)


def test_a_tint_in_a_grey_picture_fails(tmp_path: Path) -> None:
    grey = smooth()[:, :, :1]
    lighter = (doubled(grey).astype(int) + 8).astype(np.uint8)
    with pytest.raises(CheckFailed, match="colour"):
        check(saved(tmp_path, photo_of(lighter)), photo_of(grey), 2)


def test_colour_in_a_grey_result_fails(tmp_path: Path) -> None:
    grey = smooth()[:, :, :1]
    result = saved(tmp_path, photo_of(np.repeat(doubled(grey), 3, axis=2)))
    with pytest.raises(CheckFailed, match="channel"):
        check(result, photo_of(grey), 2)


def test_lost_transparency_fails(tmp_path: Path) -> None:
    photo = read(make.disc_on_black(tmp_path / "in.png"))
    result = saved(tmp_path, replace(enlarged(photo), alpha=None))
    with pytest.raises(CheckFailed, match="transparency"):
        check(result, photo, 2)


def test_what_can_hardly_be_seen_does_not_count(tmp_path: Path) -> None:
    photo = read(make.disc_on_black(tmp_path / "in.png"))
    result = enlarged(photo)
    pixels, alpha = result.pixels.copy(), result.alpha.copy()
    # Where the source shows nothing, the result has a very faint green, as a resize of alpha may leave.
    pixels[result.alpha == 0] = (0, 255, 0)
    alpha[result.alpha == 0] = 1
    mean, _ = check(saved(tmp_path, replace(result, pixels=pixels, alpha=alpha)), photo, 2)
    assert mean <= 1


def test_a_result_that_cannot_be_read_fails(tmp_path: Path) -> None:
    result = saved(tmp_path, photo_of(doubled(smooth())), ".jpg")
    result.write_bytes(result.read_bytes()[:300])
    with pytest.raises(CheckFailed, match="read"):
        check(result, photo_of(smooth()), 2)


def test_a_result_over_200_mp_is_read(tmp_path: Path) -> None:
    source = np.full((5200, 10_000, 1), 90, np.uint8)  # 52 MP, 208 MP at 2x
    result = saved(tmp_path, photo_of(doubled(source)))
    assert check(result, photo_of(source), 2) == (0, 0)
