"""A picture as an upright array: orientation, colour, depth, grey, alpha, damage and hostile names."""

import subprocess
import sys
from pathlib import Path

import make
import numpy as np
import pytest
import pyvips
from PIL import Image, ImageCms

from photos.formats import Refused
from photos.read import read

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("orientation", range(1, 9))
@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif", ".webp", ".avif", ".heic"])
def test_every_orientation_comes_out_upright(tmp_path: Path, suffix: str, orientation: int) -> None:
    path = make.oriented(tmp_path / f"a{suffix}", orientation)
    if suffix in (".avif", ".heic") and orientation != 1:
        data = path.read_bytes()
        assert b"irot" in data or b"imir" in data
    pixels = read(path).pixels
    assert pixels.shape == (32, 48, 3)
    assert np.abs(pixels.astype(int) - make.arrow().astype(int)).mean() < 3


@pytest.mark.parametrize("name", ["p3", "adobe", "srgb"])
@pytest.mark.parametrize("suffix", [".png", ".tif", ".jpg"])
def test_an_rgb_profile_and_its_values_are_kept(tmp_path: Path, name: str, suffix: str) -> None:
    profile = {
        "p3": lambda: make.builtin("p3"),
        "srgb": lambda: make.builtin("srgb"),
        "adobe": lambda: make.matrix_profile(make.ADOBE_RGB, make.ADOBE_GAMMA),
    }[name]()
    photo = read(make.tagged(tmp_path / f"a{suffix}", make.patches(), profile))
    assert photo.profile == profile
    assert photo.notes == ()
    # The values as they are, read as sRGB values on both sides.
    assert make.delta_e(photo.pixels, make.patches()) <= 2


def test_an_untagged_picture_stays_untagged(tmp_path: Path) -> None:
    photo = read(make.tagged(tmp_path / "a.png", make.patches(), None))
    assert photo.profile is None
    assert np.array_equal(photo.pixels, make.patches())


def test_a_linear_profile_is_converted_to_srgb_in_16_bits(tmp_path: Path) -> None:
    linear = make.matrix_profile(((0.64, 0.33), (0.30, 0.60), (0.15, 0.06)), 1.0)
    photo = read(make.tagged(tmp_path / "a.png", make.patches(), linear))
    expected = make.srgb_of_linear(make.patches() / 255) * 65535
    assert photo.pixels.dtype == np.uint16
    assert make.delta_e(photo.pixels / 257, expected / 257) <= 2
    assert photo.profile is not None and photo.profile != linear
    assert any("linear" in note for note in photo.notes)


@pytest.mark.parametrize("make_file", ["cicp", "gamma"])
def test_a_png_that_says_linear_by_numbers_is_converted(tmp_path: Path, make_file: str) -> None:
    chunks = make.cicp(1, 8) if make_file == "cicp" else make.gama(1.0)
    photo = read(make.png_with(tmp_path / "a.png", chunks))
    expected = make.srgb_of_linear(np.array([64, 128, 192]) / 255) * 65535
    assert np.abs(photo.pixels[0, 0] - expected).max() < 700
    assert photo.notes


def test_a_png_with_other_primaries_in_chrm_is_converted(tmp_path: Path) -> None:
    path = make.png_with(
        tmp_path / "a.png", make.gama(2.2) + make.chrm(make.ADOBE_RGB), (60, 180, 60)
    )
    red, green, blue = read(path).pixels[0, 0] / 257
    # Adobe RGB's green lies further out than sRGB's: less red in sRGB values.
    assert red < 45 and 170 < green < 200
    assert blue < 60


def test_the_usual_gamma_chunks_change_nothing(tmp_path: Path) -> None:
    srgb = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
    photo = read(make.png_with(tmp_path / "a.png", make.gama(2.2) + make.chrm(srgb)))
    assert photo.profile is None and photo.notes == ()
    assert photo.pixels[0, 0].tolist() == [64, 128, 192]


def test_cicp_goes_before_the_other_colour_chunks(tmp_path: Path) -> None:
    photo = read(make.png_with(tmp_path / "a.png", make.cicp(1, 13) + make.gama(1.0)))
    assert photo.profile is None
    assert photo.pixels[0, 0].tolist() == [64, 128, 192]


@pytest.mark.parametrize("name", ["a.png", "a.avif", "a.heic"])
def test_p3_given_as_numbers_gets_the_p3_profile(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    if name.endswith("png"):
        make.png_with(path, make.cicp(12, 13), (200, 60, 40))
    elif name.endswith("avif"):
        make.avif_nclx(path, 12, 13)
    else:
        make.heic_nclx(path, 12, 13)
    photo = read(path)
    assert photo.profile == make.builtin("p3")
    assert np.abs(photo.pixels[0, 0].astype(int) - (200, 60, 40)).max() <= 3


def test_cmyk_with_a_profile_is_converted(tmp_path: Path) -> None:
    photo = read(make.cmyk_jpeg(tmp_path / "a.jpg"))
    assert photo.pixels.dtype == np.uint16
    assert photo.pixels.shape[2] == 3
    assert make.delta_e(photo.pixels / 257, make.cmyk_as_srgb()) <= 2
    assert any("CMYK" in note for note in photo.notes)


@pytest.mark.parametrize("bits", [8, 16])
def test_lab_is_converted(tmp_path: Path, bits: int) -> None:
    path = tmp_path / "a.tif"
    if bits == 8:
        rgb, lab = ImageCms.createProfile("sRGB"), ImageCms.createProfile("LAB")
        to_lab = ImageCms.buildTransform(rgb, lab, "RGB", "LAB")
        ImageCms.applyTransform(Image.fromarray(make.patches()), to_lab).save(path)
    else:
        image = pyvips.Image.new_from_memory(make.patches().data, 96, 16, 3, "uchar")
        image.copy(interpretation="srgb").cast("float").colourspace("labs").tiffsave(str(path))
    photo = read(path)
    assert np.abs(photo.pixels / 257 - make.patches()).max() < 6
    assert any("Lab" in note for note in photo.notes)


@pytest.mark.parametrize("name", ["a.png", "a.tif"])
@pytest.mark.parametrize("channels", [1, 3])
def test_16_bits_are_read_exactly(tmp_path: Path, name: str, channels: int) -> None:
    photo = read(make.ramp16(tmp_path / name, channels))
    assert photo.pixels.dtype == np.uint16
    assert photo.pixels.shape == (256, 256, channels)
    assert len(np.unique(photo.pixels[:, :, 0])) == 65536


def test_a_10_bit_heic_keeps_its_levels_up_to_white(tmp_path: Path) -> None:
    import pillow_heif

    ramp = np.tile(np.arange(1024, dtype=np.uint16) * 64, (16, 1))
    ramp[:, -1] = 65535
    colour = np.repeat(ramp[:, :, None], 3, axis=2)
    path = tmp_path / "a.heic"
    heif = pillow_heif.from_bytes(mode="RGB;16", size=(1024, 16), data=colour.tobytes())
    heif.save(path, quality=100, chroma="444", matrix_coefficients=0)
    pixels = read(path).pixels
    assert pixels.dtype == np.uint16
    assert pixels.max() == 65535
    assert len(np.unique(pixels)) > 600  # 8 bits would leave 256
    assert np.abs(pixels.astype(int) - colour.astype(int)).mean() < 100


def test_a_10_bit_avif_is_white_at_the_top(tmp_path: Path) -> None:
    ramp = np.tile(np.arange(1024, dtype=np.uint16) * 64, (16, 1))
    ramp[:, -1] = 65535
    path = tmp_path / "a.avif"
    image = pyvips.Image.new_from_memory(np.ascontiguousarray(ramp).data, 1024, 16, 1, "ushort")
    colour = image.copy(interpretation="grey16").colourspace("rgb16")
    colour.heifsave(str(path), compression="av1", bitdepth=10, lossless=True)
    pixels = read(path).pixels
    assert pixels.dtype == np.uint16
    assert pixels.max() == 65535


def test_grey_stays_one_channel_with_its_profile(tmp_path: Path) -> None:
    from photos.profiles import grey_profile

    values = make.patches()[:, :, 0]
    plain = read(make.tagged(tmp_path / "a.jpg", values, None))
    assert plain.pixels.shape == (16, 96, 1) and plain.profile is None
    profile = grey_profile(1.8)
    tagged = read(make.tagged(tmp_path / "b.png", values, profile))
    assert tagged.profile == profile
    assert np.array_equal(tagged.pixels[:, :, 0], values)


def test_a_profile_of_another_colour_space_is_dropped_with_a_note(tmp_path: Path) -> None:
    photo = read(make.tagged(tmp_path / "a.jpg", make.patches(), make.builtin("cmyk")))
    assert photo.profile is None
    assert any("profile" in note for note in photo.notes)


def test_a_black_and_white_tiff_is_one_channel_of_black_and_white(tmp_path: Path) -> None:
    bits = np.zeros((8, 8), bool)
    bits[:, 4:] = True
    Image.fromarray(bits).save(tmp_path / "a.tif")
    pixels = read(tmp_path / "a.tif").pixels
    assert pixels.shape == (8, 8, 1)
    assert sorted(np.unique(pixels).tolist()) == [0, 255]


def test_a_palette_png_has_its_colours(tmp_path: Path) -> None:
    Image.fromarray(make.patches()).convert("P", palette=Image.Palette.ADAPTIVE).save(
        tmp_path / "a.png"
    )
    photo = read(tmp_path / "a.png")
    assert photo.alpha is None
    assert np.array_equal(photo.pixels, make.patches())


def test_hidden_black_is_filled_with_the_nearest_visible_colour(tmp_path: Path) -> None:
    photo = read(make.disc_on_black(tmp_path / "a.png"))
    assert photo.alpha is not None and photo.alpha.shape == (64, 64)
    assert photo.alpha.dtype == photo.pixels.dtype
    assert set(np.unique(photo.alpha).tolist()) == {0, 255}
    assert np.array_equal(photo.pixels, np.full((64, 64, 3), (200, 40, 40), np.uint8))


def test_visible_black_is_not_filled(tmp_path: Path) -> None:
    picture = np.zeros((8, 8, 4), np.uint8)
    picture[:, :4] = (0, 0, 0, 255)
    picture[:, 6:] = (200, 200, 200, 255)
    Image.fromarray(picture).save(tmp_path / "a.png")
    pixels = read(tmp_path / "a.png").pixels
    assert pixels[0, 3].tolist() == [0, 0, 0]
    assert pixels[0, 4].tolist() == [0, 0, 0]
    assert pixels[0, 5].tolist() == [200, 200, 200]


def test_the_extras_that_are_left_behind_are_noted(tmp_path: Path) -> None:
    notes = " / ".join(read(make.camera_jpeg(tmp_path / "a.jpg")).notes)
    assert "gain map" in notes and "motion photo" in notes and "depth" not in notes
    depth = tmp_path / "b.jpg"
    xmp = make.EXTRAS_XMP.replace(b"photos/1.0/container/item/", b"photos/1.0/depthmap/")
    Image.new("RGB", (8, 8)).save(depth, xmp=xmp)
    assert any("depth map" in note for note in read(depth).notes)
    assert read(make.oriented(tmp_path / "c.jpg", 1)).notes == ()


def test_the_extras_of_a_heic_are_noted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """pillow-heif cannot write auxiliary pictures, so what it would report is put in its place."""
    import pillow_heif

    path = make.oriented(tmp_path / "a.heic", 1)
    real = pillow_heif.open_heif

    def with_extras(*args: object, **kwargs: object) -> object:
        file = real(*args, **kwargs)
        file[0].info["aux"] = {"urn:com:apple:photo:2020:aux:hdrgainmap": [2]}
        file[0].info["depth_images"] = [object()]
        return file

    monkeypatch.setattr(pillow_heif, "open_heif", with_extras)
    notes = " / ".join(read(path).notes)
    assert "gain map" in notes and "depth map" in notes


def test_a_fully_transparent_picture_is_read(tmp_path: Path) -> None:
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(tmp_path / "a.png")
    assert read(tmp_path / "a.png").alpha.max() == 0


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif", ".webp", ".heic"])
def test_a_file_cut_in_half_is_refused(tmp_path: Path, suffix: str) -> None:
    noise = np.random.default_rng(1).integers(0, 256, (128, 128, 3), np.uint8)
    path = tmp_path / f"a{suffix}"
    if suffix == ".heic":
        import pillow_heif

        pillow_heif.from_pillow(Image.fromarray(noise)).save(path, quality=95)
    else:
        Image.fromarray(noise).save(path)
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(Refused, match="damaged|cannot be read"):
        read(path)


def test_the_reason_of_a_damaged_photo_is_one_line(tmp_path: Path) -> None:
    """libvips adds a line for each part of a large picture that it does not get."""
    noise = np.random.default_rng(1).integers(0, 256, (900, 1200, 3), np.uint8)
    path = tmp_path / "a.jpg"
    Image.fromarray(noise).save(path)
    path.write_bytes(path.read_bytes()[:100_000])
    with pytest.raises(Refused) as refused:
        read(path)
    assert str(refused.value) == "it is damaged: VipsJpeg: premature end of JPEG image"


@pytest.mark.parametrize(
    "name",
    [
        "-rf.jpg",
        'it\'s "q".jpg',
        "two\nlines.jpg",
        "a[shrink=8].jpg",
        "%d%f.jpg",
        "x" * 250 + ".jpg",
    ],
)
def test_a_hostile_name_is_only_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    make.oriented(tmp_path / name, 1)
    (tmp_path / "below").mkdir()
    monkeypatch.chdir(tmp_path / "below")
    assert read(Path("..") / name).pixels.shape == (32, 48, 3)
    monkeypatch.chdir(tmp_path)
    assert read(Path(name)).pixels.shape == (32, 48, 3)


@pytest.mark.parametrize("case", ["half", "huge", "text", "svg", "webp", "tiff_pages", "bomb_png"])
def test_a_refusal_is_quick_and_small(tmp_path: Path, case: str) -> None:
    build = {
        "half": lambda: make.half_jpeg(tmp_path / "a.jpg"),
        "huge": lambda: make.huge_header(tmp_path / "a.jpg"),
        "text": lambda: _write(tmp_path / "a.jpg", b"not a picture at all"),
        "svg": lambda: _write(tmp_path / "a.jpg", b"<svg width='99999' height='99999'/>"),
        "webp": lambda: make.several(tmp_path / "a.webp"),
        "tiff_pages": lambda: make.several(tmp_path / "a.tif"),
        "bomb_png": lambda: _write(tmp_path / "a.png", _png_claiming(60_000, 60_000)),
    }[case]
    program = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from photos.formats import Refused\n"
        "from photos.read import read\n"
        "start = time.monotonic()\n"
        "try:\n"
        "    read(Path(sys.argv[1]))\n"
        "except Refused:\n"
        # VmHWM, not ru_maxrss: Linux hands the parent's maximum on through fork and exec.
        "    peak = Path('/proc/self/status').read_text().split('VmHWM:')[1].split()[0]\n"
        "    print(time.monotonic() - start, peak)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", program, str(build())],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
        timeout=60,
    )
    seconds, kibibytes = done.stdout.split()
    assert float(seconds) < 2
    assert int(kibibytes) < 500_000


def _write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def _png_claiming(width: int, height: int) -> bytes:
    import struct
    import zlib

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + make.png_chunk(b"IHDR", header)
        + make.png_chunk(b"IDAT", zlib.compress(bytes(100_000)))
        + make.png_chunk(b"IEND", b"")
    )
