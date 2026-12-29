"""Encoding a result: under a hidden name first, with its profile, depth, grey and transparency."""

import subprocess
from pathlib import Path

import make
import numpy as np
import pytest
import pyvips

from photos import write
from photos.read import Photo, read

SUFFIXES = [".jpg", ".png", ".tif"]


def photo(
    pixels: np.ndarray, profile: bytes | None = None, alpha: np.ndarray | None = None
) -> Photo:
    return Photo(pixels, alpha, profile, ())


def written(tmp_path: Path, what: Photo, suffix: str) -> Path:
    temporary = write.write(what, tmp_path / f"out{suffix}")
    write.place(temporary, tmp_path / f"out{suffix}")
    return tmp_path / f"out{suffix}"


def tag(path: Path, name: str) -> str:
    return subprocess.run(
        ["exiftool", "-config", "", "-s3", f"-{name}", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def test_the_temporary_name_is_hidden_beside_the_target(tmp_path: Path) -> None:
    target = tmp_path / "out.jpg"
    temporary = write.write(photo(make.patches()), target)
    assert temporary.parent == tmp_path
    assert temporary.name.startswith(".") and temporary.suffix == ".jpg"
    assert not target.exists()


def test_a_long_target_name_still_gets_a_temporary_one(tmp_path: Path) -> None:
    target = tmp_path / ("x" * 250 + ".png")
    write.place(write.write(photo(make.patches()), target), target)
    assert target.is_file()


def test_place_never_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "out.png"
    target.write_bytes(b"somebody else's")
    temporary = write.write(photo(make.patches()), target)
    with pytest.raises(FileExistsError):
        write.place(temporary, target)
    assert target.read_bytes() == b"somebody else's"
    assert temporary.exists()


def test_place_works_where_hard_links_do_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr("os.link", refuse)
    target = tmp_path / "out.png"
    temporary = write.write(photo(make.patches()), target)
    write.place(temporary, target)
    assert target.is_file() and not temporary.exists()
    other = write.write(photo(make.patches()), target)
    with pytest.raises(FileExistsError):
        write.place(other, target)


@pytest.mark.parametrize("name", ["p3", "adobe", "linear_grey"])
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_the_profile_goes_in_byte_for_byte(tmp_path: Path, suffix: str, name: str) -> None:
    from photos.profiles import grey_profile

    pixels = make.patches()
    if name == "linear_grey":
        profile, pixels = grey_profile(1.8), pixels[:, :, :1]
    elif name == "p3":
        profile = make.builtin("p3")
    else:
        profile = make.matrix_profile(make.ADOBE_RGB, make.ADOBE_GAMMA)
    path = written(tmp_path, photo(pixels, profile), suffix)
    assert pyvips.Image.new_from_file(str(path)).get("icc-profile-data") == profile


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_an_untagged_photo_is_written_untagged(tmp_path: Path, suffix: str) -> None:
    path = written(tmp_path, photo(make.patches()), suffix)
    assert "icc-profile-data" not in pyvips.Image.new_from_file(str(path)).get_fields()
    assert np.abs(read(path).pixels.astype(int) - make.patches().astype(int)).max() <= 2


def test_a_jpeg_is_quality_95_without_chroma_subsampling(tmp_path: Path) -> None:
    path = written(tmp_path, photo(make.patches()), ".jpg")
    assert tag(path, "YCbCrSubSampling") == "YCbCr4:4:4 (1 1)"
    # libvips alone would subsample below quality 90.
    low = write.write(photo(make.patches()), tmp_path / "low.jpg", quality=50)
    assert tag(low, "YCbCrSubSampling") == "YCbCr4:4:4 (1 1)"
    assert low.stat().st_size < path.stat().st_size


@pytest.mark.parametrize("suffix", [".png", ".tif"])
@pytest.mark.parametrize("channels", [1, 3])
def test_16_bits_are_written_exactly(tmp_path: Path, suffix: str, channels: int) -> None:
    source = read(make.ramp16(tmp_path / "in.png", channels))
    back = read(written(tmp_path, source, suffix))
    assert back.pixels.dtype == np.uint16
    assert np.array_equal(back.pixels, source.pixels)


# Of 255: 200.39 and 200.78. Cutting off the low byte, or dividing without rounding, misses one.
@pytest.mark.parametrize(("value", "expected"), [(200 * 257 + 100, 200), (200 * 257 + 200, 201)])
def test_16_bits_are_rounded_into_a_jpeg(tmp_path: Path, value: int, expected: int) -> None:
    pixels = np.full((16, 16, 3), value, np.uint16)
    back = read(written(tmp_path, photo(pixels), ".jpg")).pixels
    assert back.dtype == np.uint8
    assert np.unique(back).tolist() == [expected]


@pytest.mark.parametrize("suffix", [".png", ".tif"])
def test_transparency_is_written(tmp_path: Path, suffix: str) -> None:
    source = read(make.disc_on_black(tmp_path / "in.png"))
    back = read(written(tmp_path, source, suffix))
    assert np.array_equal(back.alpha, source.alpha)
    assert np.array_equal(back.pixels, source.pixels)


def test_grey_stays_one_channel(tmp_path: Path) -> None:
    for suffix in SUFFIXES:
        back = read(written(tmp_path, photo(make.patches()[:, :, :1]), suffix))
        assert back.pixels.shape == (16, 96, 1)


def test_a_jpeg_cannot_take_transparency_and_leaves_nothing_behind(tmp_path: Path) -> None:
    alpha = np.full((16, 96), 128, np.uint8)
    with pytest.raises(ValueError, match="transparency"):
        write.write(photo(make.patches(), alpha=alpha), tmp_path / "out.jpg")
    assert list(tmp_path.iterdir()) == []


def test_a_write_that_fails_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(image: object, path: str, **_: object) -> None:
        Path(path).write_bytes(b"half")
        raise pyvips.Error("disk full")

    monkeypatch.setattr(pyvips.Image, "pngsave", fail, raising=False)
    with pytest.raises(pyvips.Error):
        write.write(photo(make.patches()), tmp_path / "out.png")
    assert list(tmp_path.iterdir()) == []


def test_an_unknown_suffix_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="webp"):
        write.write(photo(make.patches()), tmp_path / "out.webp")
