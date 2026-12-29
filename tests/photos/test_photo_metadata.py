"""What ExifTool carries into a result, what it changes and what it leaves out."""

import json
import subprocess
from pathlib import Path

import make
import numpy as np
import pytest
from PIL import Image

from photos import metadata, write
from photos.read import Photo, read

SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/algorithmicallyEnhanced"
DONE = metadata.Enhancement(model="x4plus", scale=2, version="0.3.0")


def tags(path: Path) -> dict[str, object]:
    done = subprocess.run(
        ["exiftool", "-config", "", "-j", "-n", "-a", "-G1", "-struct", str(path.resolve())],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)[0]


def result(tmp_path: Path, suffix: str = ".jpg", profile: bytes | None = None) -> Path:
    """A 96 x 64 result without metadata, as write() makes it."""
    pixels = np.full((64, 96, 3), 100, np.uint8)
    return write.write(Photo(pixels, None, profile, ()), tmp_path / f"result{suffix}")


def carried(source: Path, target: Path, **options: object) -> dict[str, object]:
    metadata.transfer(source, target, size=(96, 64), done=DONE, **options)
    return tags(target)


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif"])
def test_camera_date_lens_place_and_words_are_kept(tmp_path: Path, suffix: str) -> None:
    found = carried(make.camera_jpeg(tmp_path / "in.jpg"), result(tmp_path, suffix))
    assert found["IFD0:Make"] == "Cam"
    assert found["IFD0:Model"] == "M1"
    assert found["ExifIFD:LensModel"] == "L1"
    assert found["ExifIFD:DateTimeOriginal"] == "2020:01:02 03:04:05"
    assert found["GPS:GPSLatitude"] == 12.5
    assert found["IPTC:Keywords"] == "kept"
    assert found["IPTC:City"] == "Town"
    assert found["XMP-dc:Title"] == "Title"


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif"])
def test_what_changed_is_set(tmp_path: Path, suffix: str) -> None:
    found = carried(make.camera_jpeg(tmp_path / "in.jpg"), result(tmp_path, suffix))
    assert found["IFD0:Orientation"] == 1
    assert found["XMP-tiff:Orientation"] == 1
    for group in ("ExifIFD", "XMP-exif"):
        assert (found[f"{group}:ExifImageWidth"], found[f"{group}:ExifImageHeight"]) == (96, 64)
    assert (found["XMP-tiff:ImageWidth"], found["XMP-tiff:ImageHeight"]) == (96, 64)
    assert found["XMP-GPano:FullPanoWidthPixels"] == 8000
    assert found["XMP-GPano:CroppedAreaLeftPixels"] == 20
    assert found["XMP-GPano:ProjectionType"] == "equirectangular"
    assert found["XMP-iptcExt:DigitalSourceType"] == SOURCE_TYPE


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".tif"])
def test_thumbnail_and_the_promises_of_extras_are_gone(tmp_path: Path, suffix: str) -> None:
    source = make.camera_jpeg(tmp_path / "in.jpg")
    before = tags(source)
    # ExifTool 12 calls the container group XMP-Container, ExifTool 13 XMP-GContainer.
    containers = ("XMP-Container", "XMP-GContainer")
    for groups in (
        ("IFD1",),
        ("MPF0",),
        ("XMP-hdrgm",),
        containers,
        ("XMP-GCamera",),
        ("XMP-apdi",),
    ):
        assert any(name.startswith(tuple(f"{group}:" for group in groups)) for name in before), (
            groups
        )
    target = result(tmp_path, suffix)
    found = carried(source, target)
    gone = ("IFD1", "MPF", "MPImage", "XMP-hdrgm", *containers, "XMP-GCamera", "XMP-apdi")
    assert [name for name in found if name.startswith((*gone, "XMP-HDRGainMap"))] == []
    assert not any("Thumbnail" in name or "Preview" in name for name in found)
    data = target.read_bytes()
    assert b"hdr-gain-map" not in data and b"MotionPhoto" not in data


def test_without_location_no_tag_of_a_place_is_left(tmp_path: Path) -> None:
    found = carried(make.camera_jpeg(tmp_path / "in.jpg"), result(tmp_path), location=False)
    places = ("gps", "latitude", "longitude", "longtitude", "location", "city", "country")
    assert [name for name in found if any(word in name.lower() for word in places)] == []
    assert found["IFD0:Make"] == "Cam"
    assert found["IPTC:Keywords"] == "kept"


def test_a_place_that_stays_after_all_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(metadata, "_NO_LOCATION", ())
    with pytest.raises(metadata.MetadataError, match="location"):
        carried(make.camera_jpeg(tmp_path / "in.jpg"), result(tmp_path), location=False)


@pytest.mark.parametrize(("suffix", "dpi", "expected"), [(".jpg", 300, 600), (".jpg", 72, 72),
    (".png", 300, 600), (".tif", 150, 300), (".tif", 72, 72)])  # fmt: skip
def test_a_scan_resolution_grows_with_the_picture(
    tmp_path: Path, suffix: str, dpi: int, expected: int
) -> None:
    found = carried(make.camera_jpeg(tmp_path / "in.jpg", dpi=dpi), result(tmp_path, suffix))
    if suffix == ".png":
        assert found["PNG-pHYs:PixelsPerUnitX"] == pytest.approx(expected / 0.0254, abs=1)
    else:
        assert found["IFD0:XResolution"] == pytest.approx(expected)
        assert found["IFD0:ResolutionUnit"] == 2
    if suffix == ".jpg":
        assert found["JFIF:XResolution"] == expected


@pytest.mark.parametrize("source_suffix", [".jpg", ".png", ".tif"])
def test_a_resolution_said_the_formats_own_way_is_found(tmp_path: Path, source_suffix: str) -> None:
    source = tmp_path / f"in{source_suffix}"
    Image.new("RGB", (48, 32)).save(source, dpi=(300, 300))
    found = carried(source, result(tmp_path, ".jpg"))
    assert found["JFIF:XResolution"] == pytest.approx(600, abs=1)


def test_the_history_gets_one_entry_more(tmp_path: Path) -> None:
    target = result(tmp_path)
    found = carried(make.camera_jpeg(tmp_path / "in.jpg"), target)
    first, ours = found["XMP-xmpMM:History"]
    assert first["SoftwareAgent"] == "Other"
    assert ours["SoftwareAgent"] == "OpenUpscale 0.3.0"
    assert ours["Parameters"] == "model=x4plus; scale=2"
    assert ours["When"]
    assert metadata.enhancement_of(target) == DONE


def test_a_model_name_with_braces_and_commas_comes_back(tmp_path: Path) -> None:
    done = metadata.Enhancement(
        model="my {own}, [2x] | model", scale=4, version="1.0", settings="clean=no; source=5 bytes"
    )
    target = result(tmp_path)
    metadata.transfer(make.camera_jpeg(tmp_path / "in.jpg"), target, size=(96, 64), done=done)
    assert metadata.enhancement_of(target) == done


def test_a_picture_that_nobody_enhanced_says_so(tmp_path: Path) -> None:
    assert metadata.enhancement_of(make.camera_jpeg(tmp_path / "in.jpg")) is None
    assert metadata.enhancement_of(result(tmp_path)) is None


@pytest.mark.parametrize("name", ["in.png", "in.heic", "in.jpg", "in.webp"])
def test_a_source_without_metadata_gives_no_sizes_of_its_own(tmp_path: Path, name: str) -> None:
    source = make.oriented(tmp_path / name, 1)
    found = carried(source, result(tmp_path))
    assert found["XMP-iptcExt:DigitalSourceType"] == SOURCE_TYPE
    assert found["File:ImageWidth"] == 96


def test_a_turned_heic_gives_orientation_1(tmp_path: Path) -> None:
    source = make.oriented(tmp_path / "in.heic", 6)
    assert carried(source, result(tmp_path))["IFD0:Orientation"] == 1


def test_the_profile_is_that_of_the_result_not_of_the_source(tmp_path: Path) -> None:
    source = make.tagged(tmp_path / "in.jpg", make.patches(), make.builtin("p3"))
    target = result(tmp_path, ".jpg", profile=None)
    carried(source, target)
    assert read(target).profile is None
    kept = result(tmp_path, ".png", profile=make.builtin("p3"))
    carried(source, kept)
    assert read(kept).profile == make.builtin("p3")


def test_the_pixels_are_not_touched(tmp_path: Path) -> None:
    target = result(tmp_path)
    before = read(target).pixels
    carried(make.camera_jpeg(tmp_path / "in.jpg"), target)
    assert np.array_equal(read(target).pixels, before)


@pytest.mark.parametrize(
    "name", ["%d%f.jpg", "100% me.jpg", "-rf.jpg", "two\nlines.jpg", 'it\'s "q".jpg', "a|.jpg"]
)
def test_a_hostile_name_is_only_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    folder = tmp_path / "50%d of it"
    folder.mkdir()
    make.camera_jpeg(folder / "plain.jpg").rename(folder / name)
    monkeypatch.chdir(folder)
    target = result(folder)
    metadata.transfer(Path(name), Path(target.name), size=(96, 64), done=DONE)
    assert tags(target)["IFD0:Make"] == "Cam"
    (folder / "below").mkdir()
    monkeypatch.chdir(folder / "below")
    up = result(folder, ".png")
    metadata.transfer(Path("..") / name, Path("..") / up.name, size=(96, 64), done=DONE)
    assert tags(up)["IFD0:Make"] == "Cam"


def test_a_config_file_of_the_user_is_not_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make.camera_jpeg(tmp_path / "in.jpg")
    target = result(tmp_path)
    # A configuration file is a Perl program; this one leaves a mark when it is run.
    mark = tmp_path / "loaded"
    (tmp_path / ".ExifTool_config").write_text(f"open(my $f, '>', '{mark}'); close $f;\n1;\n")
    monkeypatch.setenv("EXIFTOOL_HOME", str(tmp_path))
    metadata.transfer(source, target, size=(96, 64), done=DONE)
    assert not mark.exists()


def test_a_failure_of_exiftool_is_an_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not a picture")
    with pytest.raises(metadata.MetadataError):
        metadata.transfer(make.camera_jpeg(tmp_path / "in.jpg"), broken, size=(1, 1), done=DONE)
    with pytest.raises(metadata.MetadataError):
        metadata.transfer(tmp_path / "gone.jpg", result(tmp_path), size=(96, 64), done=DONE)


def test_without_exiftool_the_error_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = result(tmp_path)
    source = make.tagged(tmp_path / "in.jpg", make.patches(), None)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(metadata.MetadataError, match="ExifTool"):
        metadata.transfer(source, target, size=(96, 64), done=DONE)
