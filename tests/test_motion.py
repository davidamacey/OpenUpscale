"""Motion handling on generated clips with a known answer. Needs ffmpeg; no GPU or Docker."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def ffmpeg(*args: object) -> str:
    command = ["ffmpeg", "-nostdin", "-v", "error", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def clip(path: Path, rate: str, vf: str, frames: int) -> Path:
    # testsrc, not testsrc2: ffmpeg's idet misreads testsrc2 as interlaced even when progressive.
    path.parent.mkdir(exist_ok=True)
    source = f"testsrc=size=360x240:rate={rate}"
    ffmpeg("-f", "lavfi", "-i", source, "-vf", vf, "-frames:v", frames, "-c:v", "ffv1", path)
    return path


def motion(function: str, *args: object) -> str:
    script = f'source "{ROOT}/scripts/motion.sh"; {function} "$@"'
    command = ["bash", "-c", script, "bash", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def frame_hashes(path: Path, vf: str = "null") -> list[str]:
    out = ffmpeg(
        "-i", path, "-vf", vf, "-fps_mode", "passthrough",
        "-pix_fmt", "yuv420p", "-f", "framemd5", "-",
    )  # fmt: skip
    return [line.split(",")[-1].strip() for line in out.splitlines() if not line.startswith("#")]


TELECINE = "telecine=first_field=top:pattern=23"
INTERLEAVE = "tinterlace=mode=interleave_top"


@pytest.mark.parametrize(
    ("rate", "vf", "expected"),
    [
        ("30000/1001", "null", "progressive"),
        ("24000/1001", TELECINE, "ivtc"),
        ("60000/1001", INTERLEAVE, "bob"),
    ],
)
def test_detects_how_frames_were_stored(tmp_path: Path, rate: str, vf: str, expected: str) -> None:
    source = clip(tmp_path / "a.mkv", rate, vf, 150)
    assert motion("detect_motion", source).split()[0] == expected


def test_inverse_telecine_returns_the_original_pictures(tmp_path: Path) -> None:
    # testsrc2 changes on every frame, so each recovered picture can be told apart exactly.
    source = "testsrc2=size=720x480:rate=24000/1001"
    original, telecined = tmp_path / "film.mkv", tmp_path / "tv.mkv"
    ffmpeg("-f", "lavfi", "-i", source, "-frames:v", 120, "-c:v", "ffv1", original)
    ffmpeg(
        "-f", "lavfi", "-i", source, "-vf", TELECINE, "-frames:v", 150, "-c:v", "ffv1", telecined
    )
    restored = frame_hashes(telecined, motion("motion_filter", "ivtc", "tff"))
    assert restored == frame_hashes(original)


def test_interlaced_video_keeps_every_field_as_a_frame(tmp_path: Path) -> None:
    source = clip(tmp_path / "i.mkv", "60000/1001", INTERLEAVE, 60)
    frames = len(frame_hashes(source))
    assert len(frame_hashes(source, motion("motion_filter", "bob", "tff"))) == 2 * frames


@pytest.mark.parametrize(("vf", "rate", "frames"), [(TELECINE, "24000/1001", 120),
                                                   ("null", "30000/1001", 150)])  # fmt: skip
def test_whole_run_with_the_plain_resize_engine(
    tmp_path: Path, vf: str, rate: str, frames: int
) -> None:
    source = clip(tmp_path / "in" / "in.mkv", rate, vf, 150)
    out = tmp_path / "out"
    result = subprocess.run(
        [ROOT / "openupscale.sh", "upscale", source, "-o", out, "--height", "720",
         "--model", "lanczos"],
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,nb_read_frames", "-of", "csv=p=0", out / "in.720p.mkv"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert probe.stdout.strip() == f"1080,720,{frames}"


def test_compare_is_blind_and_writes_a_key(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "in.mkv", "30000/1001", "null", 90)
    out = tmp_path / "out"
    # Two names for the control engine keep this test free of Docker.
    result = subprocess.run(
        [ROOT / "openupscale.sh", "compare", source, "-o", out, "--height", "720",
         "--models", "lanczos,lanczos", "--start", "0", "--seconds", "2"],
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "lanczos" not in result.stdout
    (run_dir,) = (out / "compare").iterdir()
    assert {p.name for p in run_dir.glob("*.mkv")} == {"A.mkv", "B.mkv"}
    assert (run_dir / "sheet.png").stat().st_size > 0
    assert len((run_dir / "key.csv").read_text().splitlines()) == 3


FAKE_DOCKER = """#!/usr/bin/env bash
# Stands in for docker: records the arguments and copies the input to the output.
echo "$*" >> "$FAKE_DOCKER_LOG"
while (($#)); do
    case $1 in
        -v) work=${2%:/work} ;;
        -i) in=$work${2#/work} ;;
        -o) out=$work${2#/work} ;;
    esac
    shift
done
cp "$in" "$out"
"""


@pytest.mark.parametrize(("model", "scale"), [("realesr-animevideov3", 2), ("realesrgan-plus", 4)])
def test_engine_is_called_with_a_scale_it_ships(tmp_path: Path, model: str, scale: int) -> None:
    source = clip(tmp_path / "in" / "in.mkv", "30000/1001", "null", 30)
    docker = tmp_path / "bin" / "docker"
    docker.parent.mkdir()
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    log = tmp_path / "docker.log"
    result = subprocess.run(
        [ROOT / "openupscale.sh", "upscale", source, "-o", tmp_path / "out", "--height", "480",
         "--model", model],
        env={**os.environ, "PATH": f"{docker.parent}:{os.environ['PATH']}",
             "FAKE_DOCKER_LOG": str(log), "OPENUPSCALE_ENCODER": "x265"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert f"--realesrgan-model {model} -s {scale} " in log.read_text()
