"""The measurements of a source, which settings are suggested from. Needs ffmpeg only."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from grader.source import measure

PICTURE = "mandelbrot=size=320x240:rate=25,gblur=sigma=1"


def clip(path: Path, vf: str, *coding: str, picture: str = PICTURE, seconds: int = 2) -> Path:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", picture, "-t", str(seconds), "-vf",
         f"{vf},format=yuv420p", *(coding or ("-c:v", "ffv1")), str(path)],
        check=True, timeout=60,
    )  # fmt: skip
    return path


@pytest.fixture(scope="module")
def found(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    folder = tmp_path_factory.mktemp("source")
    files = {
        "clean": clip(folder / "clean.mkv", "null"),
        "blocky": clip(folder / "blocky.avi", "null", "-c:v", "mpeg4", "-q:v", "20"),
        "noisy": clip(folder / "noisy.mkv", "noise=alls=12:allf=t"),
        "grey": clip(folder / "grey.mkv", "hue=s=0"),
    }
    return {name: measure(file) for name, file in files.items()}


def test_each_defect_shows_in_its_own_measurement(found: dict[str, dict]) -> None:
    assert found["blocky"]["blockiness"] > 1.5 * found["clean"]["blockiness"]
    assert found["noisy"]["noise"] > 0.9 > found["clean"]["noise"]
    assert found["grey"]["colour"] < 0.5
    assert found["clean"]["colour"] > 5


def test_dark_pictures_say_nothing(tmp_path: Path) -> None:
    file = clip(tmp_path / "a.mkv", "null", picture="color=black:size=320x240:rate=25")
    assert measure(file) == {"blockiness": None, "noise": None, "colour": None}


def test_a_long_video_is_read_at_several_places(tmp_path: Path) -> None:
    """Grey at first: one look at the beginning would call it black and white."""
    file = clip(
        tmp_path / "a.mkv", "hue=s='gt(t,40)'", picture="testsrc2=size=320x240:rate=2", seconds=100
    )
    assert measure(file)["colour"] > 1


def test_it_runs_where_only_ffmpeg_is_there(tmp_path: Path) -> None:
    """The web app's small image has neither PyAV, NumPy nor OpenCV."""
    file = clip(tmp_path / "a.mkv", "null")
    block = "import sys; sys.modules.update(dict.fromkeys(('av', 'cv2', 'numpy', 'torch')));"
    run = f"{block} sys.argv = ['x', {str(file)!r}]; from grader.source import main; main()"
    done = subprocess.run(
        [sys.executable, "-c", run], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert set(json.loads(done.stdout)) == {"blockiness", "noise", "colour"}
