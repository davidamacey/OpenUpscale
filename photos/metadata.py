"""The metadata of a result, written by ExifTool (https://exiftool.org/exiftool_pod.html).

Everything that ExifTool can write is copied from the source (`-tagsFromFile ... -all:all`), then what
changed is set. Left out are small pictures and every tag that promises a gain map, a depth map or a
video that the result does not have. `-config ""` loads no configuration file, `-ee` is never used, and
there is no shell. ExifTool reads `%d` in the name after -tagsFromFile as a pattern, so it is given a
link with a plain name.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

PROGRAM = "OpenUpscale"
_SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/algorithmicallyEnhanced"
_TIMEOUT = 120

# Not copied: small pictures of the old picture, and what describes parts or colours that are gone.
_NEVER = (
    "--IFD1:all", "--ThumbnailImage", "--PreviewImage", "--JpgFromRaw", "--OtherImage",
    "--PhotoshopThumbnail", "--ImageSourceData", "--XMP-xmp:Thumbnails", "--MPF:all", "--JUMBF:all",
    "--XMP-hdrgm:all", "--XMP-HDRGainMap:all", "--XMP-apdi:all", "--XMP-depthData:all",
    "--XMP-Container:all", "--XMP-GContainer:all", "--XMP-GCamera:all", "--XMP-GDepth:all",
    "--XMP-GImage:all", "--XMP-GAudio:all", "--XMP-photoshop:ICCProfile", "--XMP-photoshop:ColorMode",
)  # fmt: skip
# Not copied when the location is left out, whatever group or namespace they are in.
_NO_LOCATION = (
    "--GPS:all", "--*GPS*", "--*Latitude*", "--*Longitude*", "--*Longtitude*", "--*Location*",
    "--City", "--State", "--Country", "--CountryCode", "--Province-State",
    "--Country-PrimaryLocationCode", "--Country-PrimaryLocationName",
)  # fmt: skip
_PLACE = re.compile(
    r"gps|latitude|longitude|longtitude|location|^(city|state|country|countrycode|province-state)$",
    re.IGNORECASE,
)
_PANORAMA = (
    "CroppedAreaImageWidthPixels", "CroppedAreaImageHeightPixels", "FullPanoWidthPixels",
    "FullPanoHeightPixels", "CroppedAreaLeftPixels", "CroppedAreaTopPixels",
    "LargestValidInteriorRectLeft", "LargestValidInteriorRectTop",
    "LargestValidInteriorRectWidth", "LargestValidInteriorRectHeight",
)  # fmt: skip
# Where a resolution is written, and what its unit values are in dots per inch.
_RESOLUTIONS: tuple[tuple[str, str, str, str, dict[int, float]], ...] = (
    ("IFD0", "XResolution", "YResolution", "ResolutionUnit", {2: 1, 3: 2.54}),
    ("JFIF", "XResolution", "YResolution", "ResolutionUnit", {1: 1, 2: 2.54}),
    ("PNG-pHYs", "PixelsPerUnitX", "PixelsPerUnitY", "PixelUnits", {1: 0.0254}),
)
_SCAN_DPI = 150
_STRUCTURE = re.compile(r"[|,{}\[\]]")


class MetadataError(Exception):
    """ExifTool did not do what was asked."""


@dataclass(frozen=True)
class Enhancement:
    model: str
    scale: int
    version: str  # of OpenUpscale
    settings: str = ""  # the others, as `name=value; name=value`


def transfer(
    source: Path,
    result: Path,
    *,
    size: tuple[int, int],
    done: Enhancement,
    location: bool = True,
) -> None:
    """Give `result`, whose width and height are `size`, the metadata of `source` and its history.

    Raises:
        MetadataError: nothing usable was written; the result is not to be kept.
    """
    result = result.resolve()
    with _plain_name(source) as link:
        have = _read(link)
        arguments = [
            "-m",
            "-n",
            "-overwrite_original",
            "-tagsFromFile",
            str(link),
            "-all:all",
            *_NEVER,
        ]
        if not location:
            # A maker's own block may hold the place too, and cannot be searched.
            arguments += [*_NO_LOCATION, "-MakerNotes:all="]
        arguments += _sizes(have, size, done.scale)
        arguments += _resolution(have, result.suffix.lower(), done.scale)
        arguments += [
            "-IFD0:Orientation=1",
            f"-XMP-iptcExt:DigitalSourceType={_SOURCE_TYPE}",
            f"-XMP-xmpMM:History+={_history_entry(done)}",
        ]
        said = _run([*arguments, str(result)])
    if "1 image files updated" not in said:
        raise MetadataError(f"ExifTool wrote nothing: {said.strip()}")
    if not location:
        left = sorted(name for name in _read(result) if _PLACE.search(name.rsplit(":", 1)[-1]))
        if left:
            raise MetadataError(f"location tags are left in the result: {', '.join(left)}")


def enhancement_of(path: Path) -> Enhancement | None:
    """What OpenUpscale's last entry in the XMP history says, or None."""
    with _plain_name(path) as link:
        history = _read(link).get("XMP-xmpMM:History", [])
    for entry in reversed(history):
        agent = str(entry.get("SoftwareAgent", ""))
        found = re.fullmatch(
            r"model=(.*?); scale=(\d+)(?:; (.*))?", str(entry.get("Parameters", "")), re.DOTALL
        )
        if agent.startswith(f"{PROGRAM} ") and found:
            version = agent.removeprefix(f"{PROGRAM} ")
            return Enhancement(found[1], int(found[2]), version, found[3] or "")
    return None


@contextmanager
def _plain_name(path: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="ou-") as folder:
        link = Path(folder) / "source"
        link.symlink_to(path.resolve())
        yield link


def _run(arguments: list[str]) -> str:
    try:
        done = subprocess.run(
            # LargeFileSupport: a 16-bit result can be over 2 GB.
            ["exiftool", "-config", "", "-api", "LargeFileSupport=1", *arguments],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as error:
        raise MetadataError("ExifTool is not installed") from error
    except subprocess.TimeoutExpired as error:
        raise MetadataError(f"ExifTool took more than {_TIMEOUT} s") from error
    if done.returncode:
        raise MetadataError(f"ExifTool failed: {done.stderr.strip() or done.returncode}")
    return done.stdout


def _read(path: Path) -> dict:
    """Every tag as `group:name`, with numbers as numbers."""
    return json.loads(_run(["-j", "-n", "-a", "-G1", "-struct", str(path)]))[0]


def _sizes(have: dict, size: tuple[int, int], scale: int) -> list[str]:
    """Numbers of pixels that the source states, at the size of the result."""
    width, height = size
    new = {
        "ExifIFD:ExifImageWidth": width, "ExifIFD:ExifImageHeight": height,
        "XMP-exif:ExifImageWidth": width, "XMP-exif:ExifImageHeight": height,
        "XMP-tiff:ImageWidth": width, "XMP-tiff:ImageHeight": height,
        "XMP-tiff:Orientation": 1,
    }  # fmt: skip
    for name in _PANORAMA:
        value = have.get(f"XMP-GPano:{name}")
        if isinstance(value, int | float):
            new[f"XMP-GPano:{name}"] = round(value * scale)
    return [f"-{name}={value}" for name, value in new.items() if name in have]


def _resolution(have: dict, suffix: str, scale: int) -> list[str]:
    """A scan keeps its size on paper: a resolution of 150 dpi or more grows with the picture."""
    for group, across, down, unit, per_inch in _RESOLUTIONS:
        factor = per_inch.get(have.get(f"{group}:{unit}", 0))
        values = (have.get(f"{group}:{across}"), have.get(f"{group}:{down}"))
        if factor and all(isinstance(value, int | float) and value > 0 for value in values):
            break
    else:
        return []
    x, y = (float(value) * factor for value in values if value is not None)
    # A little under, as PNG counts whole pixels per metre: 150 dpi is stored as 149.99.
    if min(x, y) >= _SCAN_DPI - 0.5:
        x, y = x * scale, y * scale
    x, y = round(x, 2), round(y, 2)
    written = []
    if "IFD0:XResolution" in have or suffix == ".tif":
        written += [f"-IFD0:XResolution={x}", f"-IFD0:YResolution={y}", "-IFD0:ResolutionUnit=2"]
    if "XMP-tiff:XResolution" in have:
        written += [
            f"-XMP-tiff:XResolution={x}",
            f"-XMP-tiff:YResolution={y}",
            "-XMP-tiff:ResolutionUnit=2",
        ]
    if "Photoshop:XResolution" in have:
        written += [f"-Photoshop:XResolution={x}", f"-Photoshop:YResolution={y}"]
    if suffix == ".jpg":
        written += [
            f"-JFIF:XResolution={round(x)}",
            f"-JFIF:YResolution={round(y)}",
            "-JFIF:ResolutionUnit=1",
        ]
    if suffix == ".png":
        written += [
            f"-PNG-pHYs:PixelsPerUnitX={round(x / 0.0254)}",
            f"-PNG-pHYs:PixelsPerUnitY={round(y / 0.0254)}",
            "-PNG-pHYs:PixelUnits=1",
        ]
    return written


def _history_entry(done: Enhancement) -> str:
    """One xmpMM:History structure, in ExifTool's syntax (https://exiftool.org/struct.html)."""
    fields = {
        "Action": "edited",
        "SoftwareAgent": f"{PROGRAM} {done.version}",
        "Parameters": f"model={done.model}; scale={done.scale}"
        + (f"; {done.settings}" if done.settings else ""),
        "When": datetime.now(UTC).strftime("%Y:%m:%d %H:%M:%S+00:00"),
    }
    # In a structure these have a meaning of their own unless `|` stands before them.
    entry = ",".join(f"{name}={_STRUCTURE.sub(_escaped, value)}" for name, value in fields.items())
    return f"{{{entry}}}"


def _escaped(found: re.Match) -> str:
    return "|" + found[0]
