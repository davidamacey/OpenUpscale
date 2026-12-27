"""Decoding: which files the graphics card may take, and motion repair inside the runner. Needs ffmpeg; no GPU."""

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import av
import pytest

ROOT = Path(__file__).resolve().parents[1]
GLOBAL_MOTION = ROOT / "tests" / "fixtures" / "global_motion.avi"

sys.path.insert(0, str(ROOT / "runner"))
import upscale_frames as runner
from decode import DECODE_THREADS, CardDecodeFailed
from job import CannotRun, EngineOptions, Job
from on_cpu import OnCpu
from route import settled, why_cpu


def ffmpeg(*args: object) -> str:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def clip(path: Path, *coding: object, vf: str = "null", rate: str = "25", frames: int = 30) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", f"testsrc=size=320x240:rate={rate}", "-vf", vf, "-frames:v", frames,
           *coding, path)  # fmt: skip
    return path


def pictures(path: Path, vf: str = "null") -> list[list[str]]:
    """The time and the checksum of every picture."""
    text = ffmpeg("-copyts", "-i", path, "-map", "0:v:0", "-vf", vf, "-pix_fmt", "yuv420p", "-fps_mode",
                  "passthrough", "-enc_time_base", "1:1000", "-f", "framemd5", "-")  # fmt: skip
    rows = [line.split(",") for line in text.splitlines() if not line.startswith("#")]
    return [[row[2].strip(), row[5].strip()] for row in rows]


def damaged(source: Path, target: Path, *numbers: int, by: bytes = b"") -> Path:
    """A copy with these packets overwritten: by the given bytes and zeros, or by nonsense."""
    rows = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=size,pos",
                           "-of", "csv=p=0", str(source)], check=True, capture_output=True, text=True)  # fmt: skip
    packets = [tuple(map(int, row.split(",")[:2])) for row in rows.stdout.split()]
    data = bytearray(source.read_bytes())
    for number in numbers:
        size, start = packets[number]
        data[start : start + size] = by.ljust(size, b"\0") if by else b"\xff" * size
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def repaired(source: Path, target: Path, **options: object) -> dict:
    """Through the runner without changing size or colour, so that only the repair is seen."""
    shape = {"width": 320, "height": 240, "matrix": "bt709", "lossless": True, "nvenc": False}
    return runner.upscale(OnCpu(Job(source, target, "lanczos", **{**shape, **options})))


# Which files the card may decode


def kinds(path: Path) -> set[str]:
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pict_type",
               "-of", "csv=p=0", str(path)]  # fmt: skip
    done = subprocess.run(command, check=True, capture_output=True, text=True)
    return set(done.stdout.replace(",", "").split())


def test_global_motion_is_found_and_plain_mpeg4_is_not_accused(tmp_path: Path) -> None:
    plain = clip(tmp_path / "plain.avi", "-c:v", "mpeg4", "-bf", 2)
    assert "S" in kinds(GLOBAL_MOTION)
    assert kinds(plain) == {"I", "P", "B"}
    assert "global motion" in why_cpu(GLOBAL_MOTION)
    assert why_cpu(plain) is None


@pytest.mark.parametrize(("codec", "group", "card"), [("mpeg4", 100, True), ("mpeg4", 130, False),
                                                      ("mpeg2video", 130, False), ("libx264", 130, True)])  # fmt: skip
def test_long_groups_of_a_format_that_is_only_close_stay_on_the_cpu(
    tmp_path: Path, codec: str, group: int, card: bool
) -> None:
    source = clip(tmp_path / "a.mkv", "-c:v", codec, "-pix_fmt", "yuv420p", "-g", group,
                  "-sc_threshold", 1000000000, frames=140)  # fmt: skip
    why = why_cpu(source)
    assert why is None if card else "build on each other" in why


@pytest.mark.parametrize(
    ("coding", "reason"),
    [
        (("-c:v", "libx264", "-pix_fmt", "yuv420p"), None),
        (("-c:v", "libx265", "-pix_fmt", "yuv420p", "-x265-params", "log-level=error"), None),
        (("-c:v", "mpeg2video"), None),
        (("-c:v", "libx264", "-pix_fmt", "yuv420p10le"), "yuv420p10le"),
        (("-c:v", "libx264", "-pix_fmt", "yuv422p"), "yuv422p"),
        (("-c:v", "msmpeg4"), "msmpeg4v3"),
        (("-c:v", "ffv1"), "ffv1"),
        (("-c:v", "libx264", "-pix_fmt", "yuv444p", "-vf", "crop=319:239"), "yuv444p"),
    ],
)
def test_only_what_the_card_decodes_right_goes_there(
    tmp_path: Path, coding: tuple[str, ...], reason: str | None
) -> None:
    why = why_cpu(clip(tmp_path / "a.mkv", *coding))
    assert why == (reason and f"no card decoder for {reason}")


def test_the_card_decodes_only_when_asked_and_never_for_a_repair() -> None:
    job = {"source": Path("a"), "target": Path("b"), "engine": "span", "width": 2, "height": 2}
    assert settled(Job(**job)) == "the card was not asked to"
    assert settled(Job(**job, cpu_decode=None)) is None
    assert "motion" in settled(Job(**job, cpu_decode=None, filters="decimate"))


def test_a_file_the_card_gives_up_on_is_done_again_from_its_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = clip(tmp_path / "a.avi", "-c:v", "mpeg4")
    tried = []

    class GivesUp(OnCpu):
        def pictures(self, watch: object) -> object:
            tried.append(self.job.cpu_decode)
            for number, item in enumerate(super().pictures(watch)):
                if number == 20 and self.job.cpu_decode is None:
                    raise CardDecodeFailed("no more")
                yield item

    monkeypatch.setattr(runner, "choose_route", lambda job, _: GivesUp(job))
    jobs = [
        Job(
            source,
            tmp_path / name,
            "lanczos",
            width=320,
            height=240,
            lossless=True,
            cpu_decode=None,
        )
        for name in ("one.mkv", "two.mkv")
    ]
    assert runner.run_all(jobs, EngineOptions(tmp_path, tmp_path)) == 0
    # Each file has its own chance.
    assert tried == [None, "no more", None, "no more"]
    reports = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [report["frames"] for report in reports] == [30, 30]
    assert len(pictures(tmp_path / "one.mkv")) == 30


def test_a_model_that_cannot_run_here_is_refused_in_one_line(tmp_path, monkeypatch, caplog) -> None:
    def no_room(*_: object) -> None:
        raise CannotRun("the model needs 20 GB, and 10 GB are free")

    monkeypatch.setattr(runner, "choose_route", no_room)
    job = Job(tmp_path / "in.mkv", tmp_path / "out.mkv", "seedvr2-3b", 640, 480)
    assert runner.run_all([job], EngineOptions(tmp_path, tmp_path)) == 1
    assert [(record.message, record.exc_info) for record in caplog.records] == [
        ("the model needs 20 GB, and 10 GB are free", None)
    ]


# Motion repair


def chain(mode: str, parity: str) -> tuple[str, Fraction]:
    script = (
        f'source "{ROOT}/scripts/motion.sh"; motion_filter {mode} {parity}; motion_yield {mode}'
    )
    done = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    filters, share = done.stdout.split()
    return filters, Fraction(share)


@pytest.mark.parametrize(
    "coding", [("-c:v", "mpeg4", "-bf", 2), ("-c:v", "libx264", "-pix_fmt", "yuv420p")]
)
@pytest.mark.parametrize(
    ("mode", "rate", "stored", "made"),
    [
        ("ivtc", "24000/1001", "telecine=first_field=top:pattern=23", 120),
        ("match", "25", "telecine=first_field=top:pattern=2", 150),
        ("bob", "60000/1001", "tinterlace=mode=interleave_top", 300),
    ],
)
def test_the_repair_is_the_one_ffmpeg_makes(
    tmp_path: Path, coding: tuple, mode: str, rate: str, stored: str, made: int
) -> None:
    source = clip(tmp_path / "a.mkv", *coding, vf=stored, rate=rate, frames=150)
    filters, share = chain(mode, "tff")
    report = repaired(source, tmp_path / "out.mkv", filters=filters, yields=share)
    want, got = pictures(source, filters), pictures(tmp_path / "out.mkv")
    assert report["frames"] == len(got) == len(want) == made
    assert [row[1] for row in got] == [row[1] for row in want]
    # Matroska rounds to milliseconds.
    assert max(abs(int(a[0]) - int(b[0])) for a, b in zip(got, want, strict=True)) <= 1
    with av.open(str(tmp_path / "out.mkv")) as reader, av.open(str(source)) as original:
        rates = [r.streams.video[0].average_rate for r in (reader, original)]
    assert float(rates[0] / rates[1]) == pytest.approx(float(share), rel=0.01)


def test_film_with_pictures_left_out_keeps_its_time(tmp_path: Path) -> None:
    """XviD stores no picture where nothing changed. ffmpeg's decimate counts pictures and not time, so everything
    after such a place came too early for the sound."""
    whole, holes = tmp_path / "whole.mkv", tmp_path / "holes.mkv"
    telecine = "telecine=first_field=top:pattern=23"
    clip(whole, "-c:v", "ffv1", vf=telecine, rate="24000/1001", frames=150)
    left_out = "between(n,13,13)+between(n,40,62)+between(n,90,91)"
    ffmpeg("-i", whole, "-vf", f"select='not({left_out})'", "-fps_mode", "passthrough", "-c:v", "ffv1", holes)  # fmt: skip
    filters, share = chain("ivtc", "tff")
    made = []
    for source in (whole, holes):
        repaired(source, tmp_path / "out.mkv", filters=filters, yields=share)
        made.append(pictures(tmp_path / "out.mkv"))
        (tmp_path / "out.mkv").unlink()
    want, got = made
    assert len(want) == len(got) == 120
    assert max(abs(int(a[0]) - int(b[0])) for a, b in zip(want, got, strict=True)) <= 1
    # Only at the holes the pictures are others.
    assert sum(a[1] != b[1] for a, b in zip(want, got, strict=True)) <= 30


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_the_picture_is_turned_as_ffmpeg_does(tmp_path: Path, turn: int) -> None:
    flat = clip(tmp_path / "flat.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", frames=5)
    turned = tmp_path / "turned.mp4"
    ffmpeg("-display_rotation", turn, "-i", flat, "-c", "copy", turned)
    size = {"width": 320, "height": 240} if turn == 180 else {"width": 240, "height": 320}
    repaired(turned, tmp_path / "out.mkv", turn=turn, **size)
    # ffmpeg turns a picture by itself, unlike the runner's own reader.
    assert pictures(tmp_path / "out.mkv") == pictures(turned)


# The script around it


SCRIPT_ARGS = ("--height", "480", "--model", "lanczos")


def script(source: Path, out: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    command = [ROOT / "openupscale.sh", "upscale", source, "-o", out, *SCRIPT_ARGS, *args]
    return subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False,
                          env={**os.environ, "OPENUPSCALE_ENCODER": "x265", **env})  # fmt: skip


def test_docker_reads_the_source_in_place(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / 'a, "b": c.avi', "-c:v", "mpeg4", vf="setfield=tff")
    log = tmp_path / "log"
    stub = tmp_path / "bin" / "docker"
    stub.parent.mkdir()
    stub.write_text(
        '#!/usr/bin/env bash\n[[ $1 == image ]] && exit 0\nprintf "%s\\n" "$@" > "$LOG"\n'
        'find "$OUT" -type f >> "$LOG"\nexit 1\n'
    )
    stub.chmod(0o755)
    link = tmp_path / "linked.avi"
    link.symlink_to(source)
    script(link, tmp_path / "out", "--motion", "bob", "--parity", "tff", OPENUPSCALE_RUNNER="docker",
           PATH=f"{stub.parent}:{os.environ['PATH']}", LOG=str(log), OUT=str(tmp_path / "out"))  # fmt: skip
    lines = log.read_text().splitlines()
    quoted = str(source).replace('"', '""')
    assert f'type=bind,"src={quoted}",dst=/source/source.avi,readonly' in lines
    assert lines[lines.index("--input") + 1] == "/source/source.avi"
    assert lines[lines.index("--decode") + 1] == "cpu"
    assert lines[lines.index("--filters") + 1] == "bwdif=mode=send_field:parity=tff:deint=all"
    # No copy of the source, and no lossless file.
    assert [Path(line).name for line in lines if line.startswith(str(tmp_path / "out"))] == ["lock"]


def test_repaired_pictures_of_an_avi_with_b_frames_come_in_order(tmp_path: Path) -> None:
    # AVI has no showing times, and the decoder's guesses swap neighbours.
    source = clip(tmp_path / "a.avi", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", 2,
                  vf="tinterlace=mode=interleave_top", rate="50", frames=50)  # fmt: skip
    filters, share = chain("bob", "tff")
    repaired(source, tmp_path / "out.mkv", filters=filters, yields=share)
    times = [int(row[0]) for row in pictures(tmp_path / "out.mkv")]
    assert len(times) == 100
    assert {b - a for a, b in itertools.pairwise(times)} == {20}


@pytest.mark.parametrize("mode", ["bob", "ivtc"])
def test_a_recording_that_changes_size_is_repaired_to_its_end(tmp_path: Path, mode: str) -> None:
    source = tmp_path / "a.ts"
    with source.open("wb") as joined:
        for number, size in enumerate(("320x240", "352x240", "320x240")):
            part = clip(tmp_path / f"{number}.ts", "-c:v", "mpeg2video", "-output_ts_offset", number * 2,
                        vf=f"scale={size.replace('x', ':')}", frames=50)  # fmt: skip
            joined.write(part.read_bytes())
    filters, share = chain(mode, "tff")
    report = repaired(source, tmp_path / "out.mkv", filters=filters, yields=share)
    times = [int(row[0]) for row in pictures(tmp_path / "out.mkv")]
    # ffmpeg loses a picture at each joint too.
    assert report["frames"] == len(times)
    assert len(times) == pytest.approx(len(pictures(source)) * share, abs=2)
    assert times == sorted(set(times))
    # Parts as long as they were: 2 s each.
    assert 5900 <= times[-1] - times[0] <= 6000


DAMAGED = "WARNING: 1 damaged packet was left out"


@pytest.mark.parametrize("motion", ["progressive", "bob"])
@pytest.mark.parametrize(
    ("name", "coding"),
    [("a.mp4", ("-c:v", "libx264", "-pix_fmt", "yuv420p")), ("a.avi", ("-c:v", "mpeg4"))],
)
def test_one_damaged_packet_costs_one_picture_and_not_the_video(
    tmp_path: Path, name: str, coding: tuple, motion: str
) -> None:
    whole = clip(tmp_path / name, *coding, frames=100)
    source = damaged(whole, tmp_path / "in" / name, 50)
    assert len(pictures(source)) == 99
    result = script(source, tmp_path / "out", "--motion", motion, "--parity", "tff")
    assert result.returncode == 0, result.stderr
    assert DAMAGED in result.stderr
    made = pictures(tmp_path / "out" / "a.480p.mkv")
    assert len(made) == (198 if motion == "bob" else 99)
    # The picture after the gap keeps its own time.
    assert int(made[-1][0]) >= 99 * 40


def test_damage_in_the_last_packets_costs_no_more_than_the_decoder_holds(tmp_path: Path) -> None:
    whole = clip(tmp_path / "a.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", frames=100)
    source = damaged(whole, tmp_path / "b.mp4", 97)
    # The packet's own picture and one for each thread.
    assert repaired(source, tmp_path / "out.mkv")["frames"] >= 100 - 1 - DECODE_THREADS


def test_too_much_damage_still_fails(tmp_path: Path) -> None:
    whole = clip(tmp_path / "a.avi", "-c:v", "mpeg4", frames=100)
    source = damaged(whole, tmp_path / "in" / "a.avi", *range(40, 60))
    result = script(source, tmp_path / "out", "--motion", "progressive")
    assert result.returncode != 0
    assert "not published" in result.stderr
    assert not (tmp_path / "out" / "a.480p.mkv").exists()


def test_packets_that_only_say_nothing_changed_are_no_loss(tmp_path: Path) -> None:
    """MPEG-4 at 25 pictures a second: a P picture with vop_coded 0, for which every decoder shows the one before."""
    source = clip(tmp_path / "source.avi", "-c:v", "mpeg4", "-g", 100, frames=100)
    source = damaged(source, tmp_path / "in" / "a.avi", *range(40, 60), by=b"\0\0\1\xb6\x50\xcf")
    result = script(source, tmp_path / "out", "--motion", "progressive", OPENUPSCALE_ENCODER="x265")
    assert result.returncode == 0, result.stderr
    assert "missing" not in result.stdout + result.stderr
    assert len(pictures(tmp_path / "out" / "a.480p.mkv")) == 80


@pytest.mark.parametrize(("mode", "frames"), [("ivtc", 40), ("bob", 100), ("match", 50)])
def test_a_repaired_file_is_not_taken_for_one_that_lost_pictures(
    tmp_path: Path, mode: str, frames: int
) -> None:
    source = clip(tmp_path / "in" / "a.avi", "-c:v", "mpeg4", frames=50)
    result = script(source, tmp_path / "out", "--motion", mode, "--parity", "tff")
    assert result.returncode == 0, result.stderr
    assert "missing" not in result.stdout
    assert len(pictures(tmp_path / "out" / "a.480p.mkv")) == frames


@pytest.mark.parametrize(
    ("packets", "rate", "count"),
    [
        # A camcorder's fields, 50 pictures in 2 s.
        (100, "25/1", 50),
        # As many pictures at twice the rate.
        (100, "50/1", 100),
        (50, "25/1", 50),
        (100, "0/0", 100),
    ],
)
def test_two_fields_in_two_packets_are_one_picture(
    tmp_path: Path, packets: int, rate: str, count: int
) -> None:
    stub = tmp_path / "ffprobe"
    stub.write_text(
        f"#!/usr/bin/env bash\n[[ $* == *packet=* ]] || {{ echo {rate}; exit; }}\n"
        f'awk "BEGIN {{ for (i = 0; i < {packets}; i++) print i * 2 / {packets} \\",0\\" }}"\n'
    )
    stub.chmod(0o755)
    text = (ROOT / "openupscale.sh").read_text()
    probe = text[text.index("probe() {") : text.index("\n}\n", text.index("probe() {")) + 3]
    command = f'{probe}source "{ROOT}/scripts/place.sh"; picture_span x'
    done = subprocess.run(["bash", "-c", command], capture_output=True, text=True, check=True,
                          env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"})  # fmt: skip
    assert done.stdout.split()[0] == str(count)


def test_a_mirrored_picture_is_left_to_ffmpeg(tmp_path: Path) -> None:
    flat = clip(tmp_path / "flat.mp4", "-c:v", "mpeg4", frames=10)
    results = []
    for name, options in (("turned", ()), ("mirrored", ("-display_hflip",))):
        source = tmp_path / "in" / f"{name}.mp4"
        source.parent.mkdir(exist_ok=True)
        ffmpeg("-display_rotation", 90, *options, "-i", flat, "-c", "copy", source)
        done = script(source, tmp_path / "out", "--motion", "progressive")
        assert done.returncode == 0, done.stderr
        made = tmp_path / "out" / f"{name}.480p.mkv"
        want = tmp_path / f"{name}.mkv"
        ffmpeg("-i", source, "-vf", "scale=360:480:flags=lanczos", "-c:v", "ffv1", want)
        log = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", made, "-i", want, "-lavfi",
                              "ssim", "-f", "null", "-"], capture_output=True, text=True, check=True)  # fmt: skip
        results.append(float(log.stderr.rsplit("All:", 1)[1].split()[0]))
    assert min(results) > 0.9, results
