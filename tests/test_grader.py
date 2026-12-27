"""The grader's own measurements on generated clips: ffmpeg and OpenCV, no GPU and no weights.

Each measurement points the right way, the frames are well chosen, and one failure stays one failure.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grader.clips import choose_frames, survey
from grader.frames import frame_values
from grader.grade_clips import Grader
from grader.metrics import Encoding, Flicker, Halo, Reading

SIZE = (320, 240)
ENCODE = ["-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
RESIZE = "scale=640:480:flags=lanczos"


def ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *arguments], check=True, timeout=120)


@pytest.fixture(scope="module")
def copies(tmp_path_factory) -> dict[str, Path]:
    """A plain resize of a moving picture, and copies of it with one thing wrong each."""
    folder = tmp_path_factory.mktemp("copies")
    source, blocks = folder / "source.mkv", folder / "blocks.avi"
    ffmpeg("-f", "lavfi", "-i", f"mandelbrot=size={SIZE[0]}x{SIZE[1]}:rate=25,gblur=sigma=1", "-t", "3",
           "-c:v", "ffv1", str(source))  # fmt: skip
    ffmpeg("-i", str(source), "-c:v", "mpeg4", "-q:v", "20", str(blocks))
    made = {"baseline": (source, RESIZE), "blocky": (blocks, RESIZE)}
    chains = {
        "blurred": "gblur=sigma=3",
        "sharpened": "unsharp=7:7:3",
        "flickering": "eq=brightness='0.06*mod(n,2)':eval=frame",
    }
    files = {name: folder / f"{name}.mp4" for name in (*made, *chains)}
    for name, (start, chain) in made.items():
        ffmpeg("-i", str(start), "-vf", chain, *ENCODE, str(files[name]))
    for name, chain in chains.items():
        ffmpeg("-i", str(files["baseline"]), "-vf", chain, *ENCODE, str(files[name]))
    return files


@pytest.fixture(scope="module")
def found(copies) -> dict[str, dict]:
    request = {
        "baseline": str(copies["baseline"]),
        "coded_size": list(SIZE),
        "versions": {name: str(file) for name, file in copies.items()},
    }
    return Grader([Encoding(), Halo(), Flicker()]).grade(request)


def test_the_plain_resize_does_not_differ_from_itself(found):
    assert {name: reading["delta"] for name, reading in found["baseline"].items()} == {
        "blockiness": 0,
        "sharpness": 0,
        "halo": 0,
        "flicker": 0,
    }


@pytest.mark.parametrize(
    ("metric", "copy"),
    [("blockiness", "blocky"), ("sharpness", "blurred"), ("flicker", "flickering")],
)
def test_each_defect_moves_its_own_measurement_most(found, metric, copy):
    deltas = {name: readings[metric]["delta"] for name, readings in found.items()}
    assert deltas[copy] > 0
    assert max(deltas, key=deltas.get) == copy


def test_strong_sharpening_shows_as_halos_and_blocks_and_blur_do_not(found):
    halo = {name: readings["halo"]["delta"] for name, readings in found.items()}
    assert halo["sharpened"] > 0.02
    assert max(halo["blocky"], halo["blurred"]) < 0.005


def test_sharpening_reads_as_sharper(found):
    assert found["sharpened"]["sharpness"]["delta"] < 0


def test_frames_avoid_the_ends_cuts_and_black():
    choice = choose_frames(500, 25.0, cuts=[250], black=range(300, 320))
    assert len(choice.stills) == 24
    assert choice.stills == sorted(set(choice.stills))
    used = {*choice.stills, *(n for run in choice.runs for n in run)}
    assert min(used) >= 12
    assert max(used) < 488
    assert not used & {248, 249, 250, 251, *range(300, 320)}
    assert [len(run) for run in choice.runs] == [12, 12, 12]


def test_a_short_clip_gives_fewer_frames_and_a_black_one_none():
    short = choose_frames(30, 25.0, cuts=[], black=[])
    assert len(short.stills) == 6
    assert short.runs == []
    with pytest.raises(ValueError, match="no frame"):
        choose_frames(100, 25.0, cuts=[], black=range(100))


def test_cuts_and_black_pictures_are_found(tmp_path):
    file = tmp_path / "cut.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2",
           "-f", "lavfi", "-i", "color=black:size=320x240:rate=25:duration=1",
           "-f", "lavfi", "-i", "mandelbrot=size=320x240:rate=25",
           "-filter_complex", "[2:v]trim=duration=2,setpts=PTS-STARTPTS[m];[0:v][1:v][m]concat=n=3",
           *ENCODE, str(file))  # fmt: skip
    assert len(frame_values(file, "scdet")) == 125
    used = set(survey(file).stills)
    assert not used & {*range(48, 77)}


class Stub:
    names = ("stub",)

    def prepare(self, clip) -> None:
        self.clip = clip

    def measure(self, version) -> dict:
        if version.file == self.clip.baseline.file:
            return {"stub": None}
        if "blurred" in version.file.name:
            raise RuntimeError("out of memory")
        return {"stub": Reading(2.0, 1.0, 1.0)}


class Broken(Stub):
    names = ("broken",)

    def prepare(self, clip) -> None:
        raise ValueError("unreadable")


def test_one_failed_measurement_is_reported_and_the_rest_go_on(copies):
    request = {
        "baseline": str(copies["baseline"]),
        "coded_size": list(SIZE),
        "versions": {name: str(copies[name]) for name in ("baseline", "blurred", "blocky")},
    }
    found = Grader([Broken(), Stub()]).grade(request)
    assert found["baseline"] == {"broken": {"error": "ValueError"}, "stub": None}
    assert found["blurred"] == {
        "broken": {"error": "ValueError"},
        "stub": {"error": "RuntimeError"},
    }
    assert found["blocky"]["stub"] == {"value": 2.0, "baseline": 1.0, "delta": 1.0}
