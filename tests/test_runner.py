"""The model runner and how openupscale.sh calls it. Needs ffmpeg and PyAV; no GPU, Docker or torch."""

import itertools
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner" / "upscale_frames.py"

sys.path.insert(0, str(RUNNER.parent))
import upscale_frames as runner
from checks import check_brightness
from encode import ON_CPU, Encoder, VideoFile, encoders
from job import Job, Source
from on_cpu import CpuPicture, OnCpu
from weights import fuse_span

# Stands in for docker: answers "image inspect" and runs the real runner here with the plain resize.
FAKE_DOCKER = f"""#!/usr/bin/env bash
[[ $1 == image ]] && exit 0
while [[ $1 != --engine ]]; do
    [[ $1 == --mount && $2 == *,dst=/work ]] && work=${{2#*\\"src=}} && work=${{work%\\",dst=/work}}
    [[ $1 == --mount && $2 == *,dst=/source/* ]] && source=${{2#*\\"src=}} && source=${{source%\\",dst=*}}
    shift
done
shift 2
set -- "${{@/#\\/work/$work}}"
exec {sys.executable} {RUNNER} --engine lanczos "${{@/#\\/source\\/*/$source}}"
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
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "OPENUPSCALE_ENCODER": "x265",
           "OPENUPSCALE_RUNNER": "docker"}  # fmt: skip
    command = [ROOT / "openupscale.sh", "upscale", source, "-o", tmp_path / "out", "--height", "480",
               "--model", "span", "--motion", "progressive"]  # fmt: skip
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return tmp_path / "out" / f"{source.stem}.480p.mkv"


def run_plain(source: Path, target: Path, **options: object) -> dict:
    """The plain resize on the CPU, to the source's own size unless told otherwise."""
    job = Job(source, target, "lanczos", **{"width": 320, "height": 240, "nvenc": False, **options})
    return runner.upscale(OnCpu(job))


def source_clip(path: Path, *extra: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1", *extra, path)
    return path


def test_runner_keeps_uneven_frame_times(tmp_path: Path) -> None:
    # Every third frame is dropped, so the gaps between frames are not all equal.
    source = source_clip(tmp_path / "vfr.mkv", "-vf", "select=mod(n\\,3)", "-fps_mode", "vfr",
                         "-c:v", "ffv1")  # fmt: skip
    target = tmp_path / "out.mkv"
    report = run_plain(source, target)
    times = probe(source, "frame=pts_time")
    assert report["frames"] == len(times)
    assert probe(target, "frame=pts_time") == times


def test_avi_with_b_frames_plays_in_order(tmp_path: Path) -> None:
    # AVI stores no display times, so the decoder guesses them and swaps neighbours around B-frames.
    source = source_clip(tmp_path / "b.avi", "-c:v", "libx264", "-bf", "2")
    target = tmp_path / "out.mkv"
    report = run_plain(source, target)
    times = [float(t) for t in probe(target, "frame=pts_time")]
    assert len(times) == report["frames"] > 20
    gaps = [b - a for a, b in itertools.pairwise(times)]
    assert gaps == pytest.approx([0.04] * len(gaps), abs=0.002)


def test_lossless_keeps_the_exact_pictures(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "a.mkv", "-pix_fmt", "yuv420p", "-c:v", "ffv1")
    target = tmp_path / "out.mkv"
    # Same size and same matrix: nothing may change.
    report = run_plain(source, target, lossless=True, matrix="bt709")
    assert report["route"] == {"decode": "cpu", "model": "swscale-lanczos", "encode": "ffv1"}
    pictures = []
    for path in (source, target):
        with av.open(str(path)) as reader:
            pictures.append([frame.to_ndarray() for frame in reader.decode(video=0)])
    assert len(pictures[1]) == 25
    np.testing.assert_array_equal(*pictures)


@pytest.mark.parametrize("bits", [8, 10])
def test_grain_is_light_new_in_every_picture_and_in_the_brightness_only(
    tmp_path: Path, bits: int
) -> None:
    source = tmp_path / "a.mkv"
    # Black, where grain could fall below zero, beside gray.
    ffmpeg("-f", "lavfi", "-i", "color=gray:size=320x240:rate=25:duration=0.4", "-vf",
           "drawbox=w=160:t=fill:color=black,format=yuv420p", "-c:v", "ffv1", source)  # fmt: skip
    made = []
    for name, grain in (("plain", False), ("grainy", True), ("again", True)):
        target = tmp_path / f"{name}.mkv"
        run_plain(source, target, lossless=True, bits=bits, grain=grain)
        with av.open(str(target)) as reader:
            made.append(np.stack([frame.to_ndarray() for frame in reader.decode(video=0)]))
    plain, grainy, again = (pictures.astype(float) / 2 ** (bits - 8) for pictures in made)
    np.testing.assert_array_equal(grainy, again)
    np.testing.assert_array_equal(grainy[:, 240:], plain[:, 240:])
    added = (grainy - plain)[:, :240]
    assert added.std(axis=(1, 2)) == pytest.approx([4] * 10, abs=0.2)
    assert np.abs(added).max() < 25
    # Two pictures with the same grain would differ by nothing, two with their own by the root of 2 times 4.
    assert np.diff(added, axis=0).std(axis=(1, 2)) == pytest.approx([5.66] * 9, abs=0.3)


def test_an_encoder_that_fails_is_replaced_and_named(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "a.mkv", "-c:v", "ffv1")
    job = Job(source, tmp_path / "out.mkv", "lanczos", width=320, height=240)
    broken = Encoder("broken", "libx265", "yuv420p", {"preset": "no such preset"})
    with av.open(str(source)) as reader:
        frames = list(reader.decode(video=0))
        about = Source(Fraction(25), reader.streams.video[0].time_base, None)
    output = VideoFile(job, about, [broken, *encoders(replace(job, nvenc=False), on_card=False)])
    for frame in frames:
        output.write(CpuPicture(frame), frame.pts)
    output.finish()
    output.close()
    assert output.used
    assert output.used.name == "x265"
    assert output.reasons[0].startswith("broken: ")
    assert probe(job.target, "stream=codec_name") == ["hevc"]
    assert len(packets(job.target)) == 25 + 1  # and the empty one that ends a stream


def without_gpl_encoders(monkeypatch: pytest.MonkeyPatch) -> None:
    """As in the image from Docker Hub, whose PyAV has no x264 and x265."""
    left = av.codecs_available - {"libx264", "libx265"}
    monkeypatch.setattr(av, "codecs_available", left)


@pytest.mark.parametrize(("codec", "bits"), [("hevc", 8), ("hevc", 10), ("h264", 8)])
def test_a_separate_ffmpeg_encodes_the_same_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codec: str, bits: int
) -> None:
    # Pictures left out, so that a constant rate would show.
    uneven = ("-vf", "select='not(eq(n,3)+eq(n,4)+eq(n,11))'", "-fps_mode", "passthrough")
    source = source_clip(tmp_path / "a.mkv", *uneven, "-c:v", "ffv1")
    kinds = {"codec": codec, "bits": bits, "quality": "best"}
    here = run_plain(source, tmp_path / "here.mkv", **kinds)
    without_gpl_encoders(monkeypatch)
    apart = run_plain(source, tmp_path / "apart.mkv", **kinds)
    assert apart["codec"] == here["codec"] == ON_CPU[codec][1]
    assert apart["route"] == here["route"]
    about = "stream=codec_name,width,height,pix_fmt,color_space,color_range,sample_aspect_ratio"
    assert probe(tmp_path / "apart.mkv", about) == probe(tmp_path / "here.mkv", about)
    times = [sorted(at for at, _ in packets(tmp_path / f"{name}.mkv") if at is not None)
             for name in ("here", "apart")]  # fmt: skip
    assert times[0] == times[1]
    assert len(times[0]) == 22
    pictures = []
    for name in ("here", "apart"):
        with av.open(str(tmp_path / f"{name}.mkv")) as reader:
            pictures.append([frame.to_ndarray().astype(float) for frame in reader.decode(video=0)])
    depth = 4 if bits == 10 else 1
    apart_by = [np.abs(a - b).mean() / depth for a, b in zip(*pictures, strict=True)]
    # Two releases of an encoder differ a little; a wrong colour range is 10 or more.
    assert max(apart_by) < 1.5


def test_a_separate_ffmpeg_that_fails_is_not_a_finished_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    without_gpl_encoders(monkeypatch)
    monkeypatch.setitem(ON_CPU, "hevc", ("x265", "libx265", {"preset": "no such preset"}))
    source = source_clip(tmp_path / "a.mkv", "-c:v", "ffv1")
    with pytest.raises((RuntimeError, OSError, av.FFmpegError)):
        run_plain(source, tmp_path / "out.mkv")


def ways(job: Job) -> list[str]:
    """Each once: an encoder is tried again with less asked of it."""
    return list(dict.fromkeys(encoder.name for encoder in encoders(job, on_card=True)))


def test_the_card_is_tried_before_the_cpu() -> None:
    job = Job(Path("a"), Path("b"), "span", width=2, height=2)
    assert ways(job) == ["nvenc-gpu", "nvenc-cpu", "x265"]
    assert [e.name for e in encoders(replace(job, nvenc=False), on_card=True)] == ["x265"]
    assert ways(replace(job, codec="av1-cpu")) == ["svtav1"]
    deep = [e.pixel_format for e in encoders(replace(job, bits=10), on_card=True)]
    assert list(dict.fromkeys(deep)) == ["cuda", "p010le", "yuv420p10le"]


def test_a_quality_word_is_each_encoders_own_number() -> None:
    job = Job(Path("a"), Path("b"), "span", width=2, height=2)
    found = {}
    for quality in ("smaller", "balanced", "best", "12"):
        for kind in ("hevc", "h264", "av1"):
            for e in encoders(replace(job, codec=kind, quality=quality), on_card=False):
                found.setdefault(e.codec, []).append(int(e.options.get("cq") or e.options["crf"]))
    assert len(found) == 6
    for codec, numbers in found.items():
        assert numbers == sorted(numbers, reverse=True), codec
        assert len(set(numbers)) == 4, codec


def test_only_a_tall_picture_is_shared_between_the_encoders_of_a_card() -> None:
    job = Job(Path("a"), Path("b"), "span", width=2880, height=2160)
    assert "split_encode_mode" in encoders(job, on_card=True)[0].options
    # Every card gets its turn without it.
    assert "split_encode_mode" not in encoders(job, on_card=True)[1].options
    for other in (replace(job, height=1080), replace(job, codec="h264")):
        assert all("split_encode_mode" not in e.options for e in encoders(other, on_card=True))


@pytest.mark.parametrize(("has_av1", "written"), [(True, "av1"), (False, "hevc")])
def test_a_card_without_av1_writes_hevc_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    has_av1: bool, written: str,
) -> None:  # fmt: skip
    """No card here encodes AV1, so CPU encoders stand in for the card's."""
    really_open = VideoFile._open

    def card_open(self: VideoFile, encoder: Encoder) -> None:
        name, codec, options = ON_CPU[encoder.makes]
        really_open(self, Encoder(name, codec, "yuv420p", options))
        if encoder.codec == "av1_nvenc" and not has_av1:
            raise ValueError("no capable devices found")

    monkeypatch.setattr(VideoFile, "_open", card_open)
    source = source_clip(tmp_path / "a.mkv", "-c:v", "ffv1")
    report = run_plain(source, tmp_path / "out.mkv", codec="av1", nvenc=True)
    assert probe(tmp_path / "out.mkv", "stream=codec_name") == [written]
    assert report["codec"] == f"{written}_nvenc"
    assert ("this card cannot encode av1: writing hevc" in caplog.text) is not has_av1
    assert (
        any("no capable devices" in reason for reason in report["encode_fell_back"]) is not has_av1
    )


def test_several_files_with_one_start(tmp_path: Path) -> None:
    good = [source_clip(tmp_path / f"{n}.mkv", "-c:v", "ffv1") for n in range(2)]
    broken = tmp_path / "broken.mkv"
    broken.write_text("not a video")
    sources = [good[0], broken, good[1]]
    rows = [{"input": str(source), "output": f"{source}.out.mkv", "width": 640, "height": 480,
             "matrix": "bt601"} for source in sources]  # fmt: skip
    listed = tmp_path / "jobs"
    listed.write_text("".join(json.dumps(row) + "\n" for row in rows))
    command = [sys.executable, RUNNER, "--engine", "lanczos", "--encoder", "x265", "--jobs", listed]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    reports = [json.loads(line) for line in result.stdout.splitlines()]
    assert [report["input"] for report in reports] == ["0.mkv", "1.mkv"]
    assert result.returncode == 1
    assert "broken.mkv" in result.stderr
    assert not Path(rows[1]["output"]).exists()
    for row in (rows[0], rows[2]):
        assert probe(Path(row["output"]), "stream=width,height") == ["640", "480"]


def test_stage_times_add_up_to_the_whole_run(tmp_path: Path) -> None:
    source = source_clip(tmp_path / "a.mkv", "-vf", "loop=3:25", "-c:v", "ffv1")
    began = time.perf_counter()
    report = run_plain(source, tmp_path / "out.mkv")
    elapsed = time.perf_counter() - began
    assert report["frames"] == 100
    # The first 50 frames are warm-up.
    assert report["timed_frames"] == 50
    assert "decode" in report["read"]
    assert {"resize", "encode"} < set(report["write"])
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
    assert fuse_span(model) == 1
    assert block.updates == 1
    assert model.inner.block is block.eval_conv
    assert model.inner.relu is relu
    assert model.other is other


@pytest.mark.parametrize("shift", [120.0, float("nan")])
def test_black_output_is_refused(shift: float) -> None:
    check_brightness(3.0, 0)
    with pytest.raises(RuntimeError, match="frame 7: .* engine output is wrong"):
        check_brightness(shift, 7)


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
    # python3 on PATH: the real runner, with the model swapped for the plain resize.
    (bin_dir / "python3").write_text(
        f'#!/usr/bin/env bash\nexec {sys.executable} "${{@/#span/lanczos}}"\n'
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


def test_sound_stays_in_step_with_a_picture_that_starts_late(tmp_path: Path) -> None:
    late = tmp_path / "in" / "late.mkv"
    late.parent.mkdir()
    ffmpeg("-f", "lavfi", "-i", "sine=duration=2", "-itsoffset", "0.6", "-f", "lavfi", "-i",
           "testsrc=size=320x240:rate=25:duration=1", "-map", "1:v", "-map", "0:a", "-c:v", "mpeg4",
           "-c:a", "flac", late)  # fmt: skip
    out = upscale(tmp_path, late)
    starts = [float(probe(out, "stream=start_time", stream)[0]) for stream in ("v:0", "a:0")]
    assert starts[0] - starts[1] == pytest.approx(0.6, abs=0.05)
