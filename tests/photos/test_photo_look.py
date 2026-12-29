"""The program that reads photos for the web app, on generated pictures."""

import json
import subprocess
import sys
from pathlib import Path

import make
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]


def ask(*lines: dict) -> list[dict]:
    said = subprocess.run(
        [sys.executable, "-m", "photos.look"],
        input="".join(json.dumps(line) + "\n" for line in lines),
        capture_output=True, text=True, cwd=ROOT, timeout=60, check=True,
    )  # fmt: skip
    return [json.loads(line) for line in said.stdout.splitlines()]


def test_every_file_gets_its_facts_or_the_reason_in_order(tmp_path: Path) -> None:
    turned = make.oriented(tmp_path / "a.heic", 6)
    damaged = tmp_path / "b.jpg"
    damaged.write_text("not a picture")
    camera = make.camera_jpeg(tmp_path / "c.jpg")
    first, second, third = ask(*({"source": str(path)} for path in (turned, damaged, camera)))
    assert (first["width"], first["height"], first["format"], first["bits"]) == (48, 32, "heic", 8)
    assert first["size_bytes"] == turned.stat().st_size and first["alpha"] is False
    assert list(second) == ["refused"] and "not a picture" in second["refused"]
    assert "the HDR gain map was left out" in third["notes"]


def test_the_colour_is_named_for_people(tmp_path: Path) -> None:
    wide = make.tagged(tmp_path / "a.jpg", make.patches(), make.builtin("p3"))
    plain = make.tagged(tmp_path / "b.png", make.patches(), None)
    print_ = make.cmyk_jpeg(tmp_path / "c.jpg")
    numbers = make.png_with(tmp_path / "d.png", make.cicp(12, 13))
    colours = ask(*({"source": str(path)} for path in (wide, plain, print_, numbers)))
    assert "P3" in colours[0]["colour"]
    assert colours[1]["colour"] == "sRGB"
    assert colours[2]["notes"] == ["converted from CMYK to sRGB"]
    assert colours[3]["colour"] == "Display P3"


@pytest.mark.parametrize(("area", "size"), [([4, 2, 40, 20], (40, 20)), (None, (24, 16))])
def test_a_picture_is_written(tmp_path: Path, area: list | None, size: tuple) -> None:
    source = make.oriented(tmp_path / "a.png", 6)
    asked = {"source": str(source), "target": str(tmp_path / "b.webp"), "lossless": True}
    assert ask({**asked, "area": area, "max_side": None if area else 24}) == [{}]
    with Image.open(tmp_path / "b.webp") as shown:
        assert (shown.format, shown.size) == ("WEBP", size)


def test_an_area_outside_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    source = make.oriented(tmp_path / "a.png", 1)
    target = tmp_path / "b.webp"
    asked = {"source": str(source), "target": str(target), "max_side": None, "lossless": True}
    (said,) = ask({**asked, "area": [40, 0, 20, 20]})
    assert "not inside" in said["refused"] and not target.exists()
