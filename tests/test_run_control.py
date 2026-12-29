"""A failed or interrupted run must never leave a finished-looking file. Needs ffmpeg only."""

import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "openupscale.sh"

# Stands in for docker. $work, $in and $out are host paths taken from the real arguments.
DOCKER_HEAD = r"""#!/usr/bin/env bash
[[ $1 == image ]] && exit 0
while (($#)); do
    case $1 in
        --mount)
            [[ $2 != *,dst=/work ]] || { work=${2#*\"src=} && work=${work%\",dst=/work}; }
            [[ $2 != *,dst=/source/* ]] || { in=${2#*\"src=} && in=${in%\",dst=*}; }
            ;;
        --output) out=$work${2#/work} ;;
        --engine) engine=$2 ;;
        --width) width=$2 ;;
        --height) height=$2 ;;
        --codec) codec=$2 ;;
        --bits) bits=$2 ;;
    esac
    shift
done
declare -A libraries=([hevc]=libx265 [h264]=libx264 [av1]=${AV1_ENCODER:-libsvtav1} [av1-cpu]=libsvtav1)
((bits == 8)) && pixels=yuv420p || pixels=yuv420p10le
resize() {
    ffmpeg -nostdin -v error -y -i "$in" -an -vf "scale=$width:$height$1,format=$pixels" \
        -c:v "${libraries[$codec]}" "$out"
}
"""
COPY = "resize\n"
FAIL_AFTER_PARTIAL_OUTPUT = 'cp "$in" "$out"\nexit 1\n'
# An engine can close its file and exit 0 when interrupted.
SWALLOW_INTERRUPT = """echo run >> "$MARKER"
trap 'cp "$in" "$out"; exit 0' INT
for _ in {1..100}; do sleep 0.1; done
cp "$in" "$out"
"""
PAINT_BLACK = '[[ $engine == lanczos ]] && resize || resize ",drawbox=color=black:t=fill"\n'


def clip(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
         "testsrc=size=320x240:rate=25:duration=1", "-c:v", "mpeg4", str(path)],
        check=True,
    )  # fmt: skip
    return path


def environment(tmp_path: Path, body: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in {"docker": DOCKER_HEAD + body, "nvidia-smi": "#!/bin/sh\n"}.items():
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "OPENUPSCALE_ENCODER": "x265",
        "OPENUPSCALE_RUNNER": "docker",
        "MARKER": str(tmp_path / "marker"),
    }


def run(env: dict[str, str], *args: object) -> subprocess.CompletedProcess[str]:
    command = [str(a) for a in args]
    return subprocess.run(command, env=env, capture_output=True, text=True, check=False)


def upscale_args(source: Path, out: Path) -> list[object]:
    return [SCRIPT, "upscale", source, "-o", out, "--height", "480", "--motion", "progressive"]


def test_failed_engine_publishes_nothing(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    out = tmp_path / "out"
    result = run(environment(tmp_path, FAIL_AFTER_PARTIAL_OUTPUT), *upscale_args(source, out))
    assert result.returncode != 0
    assert "failed:" in result.stderr
    assert list(out.iterdir()) == []


def test_a_card_without_av1_makes_an_hevc_file_and_the_script_says_so(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    asked = [*upscale_args(source, tmp_path / "out"), "--codec", "av1", "--container", "mp4"]
    result = run({**environment(tmp_path, COPY), "AV1_ENCODER": "libx265"}, *asked)
    assert result.returncode == 0, result.stderr
    assert "note: this card has no AV1 encoder" in result.stdout
    made = run(dict(os.environ), "ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
               "stream=codec_name,codec_tag_string", "-of", "csv=p=0", tmp_path / "out/a.480p.mp4")  # fmt: skip
    # With the tag that Apple's players ask for, though AV1 was asked for.
    assert made.stdout.strip() == "hevc,hvc1"


def test_one_bad_file_does_not_stop_the_folder(tmp_path: Path) -> None:
    clip(tmp_path / "in" / "b.avi")
    (tmp_path / "in" / "a.avi").write_text("not a video")
    out = tmp_path / "out"
    result = run(environment(tmp_path, COPY), *upscale_args(tmp_path / "in", out))
    assert result.returncode != 0
    assert "1 of 2 files failed" in result.stderr
    assert [p.name for p in out.iterdir()] == ["b.480p.mkv"]


def test_interrupt_publishes_nothing_and_stops_the_folder(tmp_path: Path) -> None:
    clip(tmp_path / "in" / "a.avi")
    clip(tmp_path / "in" / "b.avi")
    out, marker = tmp_path / "out", tmp_path / "marker"
    env = environment(tmp_path, SWALLOW_INTERRUPT)
    command = [str(a) for a in upscale_args(tmp_path / "in", out)]
    # Whatever started the tests may ignore Ctrl-C (a background job of a script does), and children inherit that.
    # A signal that is handled here, rather than ignored, is back to its default in the child.
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        process = subprocess.Popen(command, env=env, start_new_session=True)
    finally:
        signal.signal(signal.SIGINT, before)
    with process:
        deadline = time.monotonic() + 30
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert marker.exists(), "the engine never started"
        os.killpg(process.pid, signal.SIGINT)
        assert process.wait(timeout=30) != 0
    assert marker.read_text().split() == ["run"]
    assert list(out.iterdir()) == []


def test_compare_reports_a_failed_engine(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    env = environment(tmp_path, FAIL_AFTER_PARTIAL_OUTPUT)
    result = run(env, SCRIPT, "compare", source, "-o", tmp_path / "out", "--start", "0",
                 "--seconds", "1", "--models", "anime,anime")  # fmt: skip
    assert result.returncode != 0
    assert "run failed, see" in result.stderr


@pytest.mark.parametrize(("engine", "passes"), [(COPY, True), (PAINT_BLACK, False)])
def test_gpu_smoke_accepts_a_picture_and_rejects_black(
    tmp_path: Path, engine: str, passes: bool
) -> None:
    result = run(
        environment(tmp_path, engine),
        ROOT / "scripts" / "gpu_smoke.sh",
        "0",
        "anime",
    )
    assert (result.returncode == 0) is passes, result.stdout + result.stderr
    assert ("ok   anime" in result.stdout) is passes
    # For its picture, and not for something else that went wrong.
    assert (
        "FAIL anime: expected 960,720,50 and similarity over 0.5, got 960,720,50" in result.stderr
    ) is not passes
    assert [line for line in result.stderr.splitlines() if line.startswith("FAIL")][1:] == []
    assert "photo with" not in result.stdout + result.stderr, "only what was named"


def test_a_model_runs_in_the_runner_image(tmp_path: Path) -> None:
    env = environment(tmp_path, COPY)
    docker = tmp_path / "bin" / "docker"
    docker.write_text(docker.read_text().replace("\n", '\necho "$*" >> "$MARKER"\n', 1))
    source = clip(tmp_path / "in" / "a.avi")
    result = run(env, *upscale_args(source, tmp_path / "out"), "--model", "span")
    assert result.returncode == 0, result.stderr
    asked = (tmp_path / "marker").read_text().splitlines()
    assert asked[0] == "image inspect openupscale-runner:local"
    assert " openupscale-runner:local --engine span " in asked[1]
