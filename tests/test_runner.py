"""The model runner and how openupscale.sh calls it. Needs ffmpeg and PyAV; no GPU, Docker or torch."""

import itertools
import os
import subprocess
import sys
import time
from pathlib import Path

import av
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner" / "upscale_frames.py"

sys.path.insert(0, str(RUNNER.parent))
import upscale_frames as runner

# Stands in for docker: answers "image inspect" and runs the real runner here with no model.
FAKE_DOCKER = f"""#!/usr/bin/env bash
[[ $1 == image ]] && exit 0
while (($#)); do
    case $1 in
        -v) work=${{2%:/work}} ;;
        --input) in=$work${{2#/work}} ;;
        --output) out=$work${{2#/work}} ;;
        --matrix) matrix=$2 ;;
    esac
    shift
done
exec {sys.executable} {RUNNER} --engine copy --input "$in" --output "$out" --matrix "$matrix"
"""


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *map(str, args)], check=True)


def probe(path: Path, entries: str, stream: str = "v:0") -> list[str]:
    command = ["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", entries,
               "-of", "default=nw=1:nk=1", str(path)]  # fmt: skip
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.split()


def packets(path: Path) -> list[tuple[int | None, bytes]]:
    with av.open(str(path)) as reader:
        return [(packet.pts, bytes(packet)) for packet in reader.demux(video=0)]


def upscale(tmp_path: Path, source: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "OPENUPSCALE_ENCODER": "x265"}
    command = [ROOT / "openupscale.sh", "upscale", source, "-o", tmp_path / "out", "--height", "480",
               "--model", "span", "--motion", "progressive"]  # fmt: skip
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return tmp_path / "out" / f"{source.stem}.480p.mkv"


def run_copy(source: Path, target: Path, **options: object) -> dict:
    return runner.upscale(runner.Job(source, target, "copy", ROOT, **options))


def source_clip(path: Path, *extra: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1", *extra, path)
    return path


def test_runner_keeps_uneven_frame_times(tmp_path: Path) -> None:
    # Every third frame is dropped, so the gaps between frames are not all equal.
    source = source_clip(tmp_path / "vfr.mkv", "-vf", "select=mod(n\\,3)", "-fps_mode", "vfr",
                         "-c:v", "ffv1")  # fmt: skip
    target = tmp_path / "out.mkv"
    report = run_copy(source, target)
    times = probe(source, "frame=pts_time")
    assert report["frames"] == len(times)
    assert probe(target, "frame=pts_time") == times


def test_avi_with_b_frames_plays_in_order(tmp_path: Path) -> None:
    # AVI stores no display times, so the decoder guesses them and swaps neighbours around B-frames.
    source = source_clip(tmp_path / "b.avi", "-c:v", "libx264", "-bf", "2")
    target = tmp_path / "out.mkv"
    report = run_copy(source, target)
    times = [float(t) for t in probe(target, "frame=pts_time")]
    assert len(times) == report["frames"] > 20
    gaps = [b - a for a, b in itertools.pairwise(times)]
    assert gaps == pytest.approx([0.04] * len(gaps), abs=0.002)


def test_lossless_keeps_the_exact_pictures(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "a.mkv", "-pix_fmt", "yuv420p", "-c:v", "ffv1")
    target = tmp_path / "out.mkv"
    run_copy(source, target, lossless=True)
    assert probe(target, "stream=codec_name,pix_fmt") == ["ffv1", "yuv420p"]
    # What the runner should do to each picture, done here directly: to RGB and back.
    expected = []
    with av.open(str(source)) as reader:
        for frame in reader.decode(video=0):
            rgb = frame.reformat(format="rgb24", src_colorspace="itu601").to_ndarray()
            back = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            expected.append(back.reformat(format="yuv420p", dst_colorspace="itu601").to_ndarray())
    with av.open(str(target)) as reader:
        written = [frame.to_ndarray() for frame in reader.decode(video=0)]
    assert len(written) == 25
    np.testing.assert_array_equal(written, expected)


def test_batches_give_the_same_file_and_keep_the_last_frames(tmp_path: Path, monkeypatch) -> None:
    sizes = []

    class Recorder(runner.Copy):
        def __call__(self, rgb, lap):
            sizes.append(len(rgb))
            return super().__call__(rgb, lap)

    monkeypatch.setattr(runner, "make_engine", lambda *_: Recorder())
    source = source_clip(tmp_path / "a.mkv", "-c:v", "ffv1")
    one, four = tmp_path / "one.mkv", tmp_path / "four.mkv"
    run_copy(source, one, lossless=True)
    run_copy(source, four, lossless=True, batch=4)
    assert sizes == [1] * 25 + [4] * 6 + [1]
    assert packets(four) == packets(one)


def test_stage_times_add_up_to_the_whole_run(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "a.mkv", "-vf", "loop=3:25", "-c:v", "ffv1")
    began = time.perf_counter()
    report = run_copy(source, tmp_path / "out.mkv")
    elapsed = time.perf_counter() - began
    assert report["frames"] == 100
    # The first 50 frames are warm-up.
    assert report["timed_frames"] == 50
    assert {"decode", "colour_in"} < set(report["read"])
    assert {"colour_out", "encode"} < set(report["write"])
    assert sum(report["write"].values()) == pytest.approx(report["wall_seconds"], rel=0.05)
    assert 0 < report["wall_seconds"] < elapsed


class Module:
    """As much of torch.nn.Module as fuse_span uses."""

    def __init__(self, **children: object) -> None:
        self.__dict__.update(children)

    def named_children(self) -> list[tuple[str, object]]:
        return list(self.__dict__.items())


class Conv3XC(Module):
    def __init__(self, has_relu: bool) -> None:
        self.has_relu = has_relu
        self.eval_conv = Module()
        self.updates = 0

    def update_params(self) -> None:
        self.updates += 1


def test_span_weights_are_fused_once_and_other_layers_are_left() -> None:
    block, relu, other = Conv3XC(has_relu=False), Conv3XC(has_relu=True), Module()
    model = Module(inner=Module(block=block, relu=relu), other=other)
    assert runner.fuse_span(model) == 1
    assert block.updates == 1
    assert model.inner.block is block.eval_conv
    assert model.inner.relu is relu
    assert model.other is other


@pytest.mark.parametrize("shift", [120.0, float("nan")])
def test_black_output_is_refused(tmp_path: Path, monkeypatch, shift: float) -> None:
    class Broken:
        def __call__(self, rgb, lap):
            return runner.Upscaled(np.zeros_like(rgb), np.full(len(rgb), shift))

    source = source_clip(tmp_path / "a.mkv", "-c:v", "ffv1")
    monkeypatch.setattr(runner, "make_engine", lambda *_: Broken())
    with pytest.raises(RuntimeError, match="frame 0: .* engine output is wrong"):
        run_copy(source, tmp_path / "out.mkv")


def test_new_engine_goes_through_the_whole_script(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "in" / "a.mkv", "-f", "lavfi", "-i", "sine=duration=1",
                         "-c:v", "mpeg4", "-c:a", "aac")  # fmt: skip
    out = upscale(tmp_path, source)
    assert probe(out, "stream=width,height") == ["640", "480"]
    assert probe(out, "stream=codec_name", "a:0") == ["aac"]
    assert probe(out, "stream=color_space") == ["bt709"]


def test_rotated_phone_video_stays_upright(tmp_path: Path) -> None:
    flat = source_clip(tmp_path / "flat.mp4", "-c:v", "mpeg4")
    turned = tmp_path / "in" / "turned.mp4"
    turned.parent.mkdir()
    ffmpeg("-display_rotation", "90", "-i", flat, "-c", "copy", turned)
    assert probe(upscale(tmp_path, turned), "stream=width,height") == ["360", "480"]


def test_mp4_subtitles_do_not_fail_the_file(tmp_path: Path) -> None:
    subtitles = tmp_path / "s.srt"
    subtitles.write_text("1\n00:00:00,000 --> 00:00:00,900\nhello\n")
    source = source_clip(tmp_path / "in" / "s.mp4", "-i", subtitles, "-c:v", "mpeg4",
                         "-c:s", "mov_text")  # fmt: skip
    assert probe(upscale(tmp_path, source), "stream=codec_name", "s:0") == ["subrip"]


def test_local_mode_runs_the_runner_without_docker(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "in" / "a.mkv", "-c:v", "mpeg4")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # python3 on PATH: the real runner, with the model swapped for the copy engine.
    (bin_dir / "python3").write_text(
        f'#!/usr/bin/env bash\nexec {sys.executable} "${{@/#span/copy}}"\n'
    )
    (bin_dir / "docker").write_text("#!/usr/bin/env bash\nexit 99\n")
    for tool in ("python3", "docker"):
        (bin_dir / tool).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "OPENUPSCALE_ENCODER": "x265",
           "OPENUPSCALE_RUNNER": "local"}  # fmt: skip
    command = [ROOT / "openupscale.sh", "upscale", source, "-o", tmp_path / "out", "--height", "480",
               "--model", "span", "--motion", "progressive"]  # fmt: skip
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert probe(tmp_path / "out" / "a.480p.mkv", "stream=width,height") == ["640", "480"]
