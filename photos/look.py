"""Facts and small pictures for the web app, in a program of its own: `python -m photos.look`.

A damaged file can crash the libraries that read it, or make them take all the memory. Here it only ends this
program, and its limit on memory holds for nothing else. Lines of JSON come in, and each gets one line in return:

    {"source": "/a.jpg"}
    {"width": 4000, "height": 3000, "size_bytes": 1, "format": "jpeg", "bits": 8, "colour": "...", "alpha": false,
     "notes": []}

    {"source": "/a.jpg", "target": "/b.webp", "area": [0, 0, 512, 512], "max_side": null, "lossless": true}
    {}

A photo that is not taken gets {"refused": "why"}.
"""

from __future__ import annotations

import json
import os
import resource
import sys
from pathlib import Path
from typing import Any

# A result of 400 MP needs 2.1 GB of addresses; an honest file needs no more.
MEMORY_BYTES = 3 * 2**30

if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    # Read when the libraries are loaded. Each thread of numpy's would reserve addresses for itself.
    os.environ.update(OPENBLAS_NUM_THREADS="1", VIPS_CONCURRENCY="2")

from photos.formats import Refused
from photos.inspect import Facts, inspect
from photos.libvips import pyvips
from photos.picture import picture

_NAMES = {"rgb": "sRGB", "grey": "grey", "cmyk": "CMYK", "lab": "Lab"}
_P3 = 12


def facts(source: Path) -> dict[str, Any]:
    """What the header says, for people. Raises Refused."""
    found = inspect(source)
    return {
        "width": found.width,
        "height": found.height,
        "size_bytes": source.stat().st_size,
        "format": found.format,
        "bits": found.depth,
        "colour": _colour(found),
        "alpha": found.alpha,
        "notes": [*found.notes, *_converted(found)],
    }


def _colour(found: Facts) -> str:
    if found.colour.icc and (name := _profile_name(found.colour.icc)):
        return name
    if found.colour.cicp and found.colour.cicp[0] == _P3:
        return "Display P3"
    return _NAMES[found.kind]


def _profile_name(profile: bytes) -> str:
    """The description in an ICC profile; lcms2 reads it for Pillow."""
    from io import BytesIO

    from PIL import ImageCms

    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(BytesIO(profile)))
    except (ImageCms.PyCMSError, OSError):
        return ""
    return "".join(letter for letter in name if letter.isprintable()).strip()[:80]


def _converted(found: Facts) -> list[str]:
    return [f"converted from {_NAMES[found.kind]} to sRGB"] if found.kind in ("cmyk", "lab") else []


def answer(asked: dict[str, Any]) -> dict[str, Any]:
    source = Path(asked["source"])
    try:
        if "target" not in asked:
            return facts(source)
        area = tuple(asked["area"]) if asked["area"] else None
        shown = picture(source, area=area, max_side=asked["max_side"], lossless=asked["lossless"])
        Path(asked["target"]).write_bytes(shown)
    except Refused as why:
        return {"refused": str(why)}
    except ValueError as error:
        return {"refused": str(error)}
    except (MemoryError, pyvips.Error):
        return {"refused": "it could not be read"}
    return {}


def main() -> None:
    for line in sys.stdin:
        print(json.dumps(answer(json.loads(line))), flush=True)


if __name__ == "__main__":
    main()
