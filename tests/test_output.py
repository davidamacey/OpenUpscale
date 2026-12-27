"""The finished file: codec, depth, container, sound and subtitles as asked. Needs ffmpeg with CPU encoders only."""

from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "openupscale.sh"
SRT = "1\n00:00:00,000 --> 00:00:00,500\nHello\n"


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)], check=True)


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Picture, sound that MP4 cannot hold, and text subtitles."""
    folder = tmp_path_factory.mktemp("in")
    (folder / "a.srt").write_text(SRT)
    clip = folder / "a.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=128x96:rate=25:duration=0.6",
           "-f", "lavfi", "-i", "sine=duration=0.6", "-i", folder / "a.srt",
           "-c:v", "mpeg4", "-c:a", "libvorbis", "-ac", "2", "-c:s", "srt", clip)  # fmt: skip
    return clip


@pytest.fixture(scope="module")
def pictured(source: Path) -> Path:
    """The same with picture subtitles, as a disc has them: one empty segment of a Blu-ray track."""
    folder = source.parent / "pictured"
    folder.mkdir()
    (folder / "a.sup").write_bytes(b"PG" + struct.pack(">IIBH", 9000, 0, 0x80, 0))
    clip = folder / "a.mkv"
    ffmpeg("-i", source, "-f", "sup", "-i", folder / "a.sup", "-map", "0:v", "-map", "1:s",
           "-c", "copy", clip)  # fmt: skip
    return clip


def run(command: str, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), command, *map(str, args)], capture_output=True, text=True, check=False,
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265"},
    )  # fmt: skip


def upscale(source: Path, out: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return run("upscale", source, "-o", out, "--height", "480", "--model", "lanczos",
               "--motion", "progressive", *args)  # fmt: skip


def streams(file: Path) -> dict[str, dict]:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_streams", str(file)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return {stream["codec_type"]: stream for stream in json.loads(done.stdout)["streams"]}


@pytest.mark.parametrize(
    ("args", "name", "expected"),
    [
        ([], "a.480p.mkv", ("hevc", "yuv420p", "vorbis", "subrip")),
        (["--codec", "h264", "--quality", "smaller"], "a.480p.mkv",
         ("h264", "yuv420p", "vorbis", "subrip")),
        (["--bits", "10", "--audio", "aac"], "a.480p.mkv",
         ("hevc", "yuv420p10le", "aac", "subrip")),
        (["--codec", "av1-cpu", "--bits", "10"], "a.480p.mkv",
         ("av1", "yuv420p10le", "vorbis", "subrip")),
        (["--container", "mp4", "--quality", "best"], "a.480p.mp4",
         ("hevc", "yuv420p", "aac", "mov_text")),
        (["--container", "mp4", "--codec", "h264"], "a.480p.mp4",
         ("h264", "yuv420p", "aac", "mov_text")),
    ],
)  # fmt: skip
def test_the_file_is_what_was_asked_for(
    tmp_path: Path, source: Path, args: list[str], name: str, expected: tuple
) -> None:
    result = upscale(source, tmp_path, *args)
    assert result.returncode == 0, result.stderr
    assert [file.name for file in tmp_path.iterdir()] == [name]
    found = streams(tmp_path / name)
    assert (
        found["video"]["codec_name"],
        found["video"]["pix_fmt"],
        found["audio"]["codec_name"],
        found["subtitle"]["codec_name"],
    ) == expected
    if name.endswith("mp4") and expected[0] == "hevc":
        # What Apple's players ask for.
        assert found["video"]["codec_tag_string"] == "hvc1"
        # The index comes first, so that a browser can start at once.
        data = (tmp_path / name).read_bytes()
        assert data.index(b"moov") < data.index(b"mdat")


def test_a_repaired_picture_goes_into_mp4_too(tmp_path: Path, source: Path) -> None:
    """The lossless file between the repair and the model is always mkv, which cannot hold MP4's subtitles."""
    result = upscale(source, tmp_path, "--container", "mp4", "--motion", "bob", "--parity", "tff")
    assert result.returncode == 0, result.stderr
    found = streams(tmp_path / "a.480p.mp4")
    assert (found["subtitle"]["codec_name"], found["audio"]["codec_name"]) == ("mov_text", "aac")


def test_a_smaller_quality_gives_a_smaller_file(tmp_path: Path, source: Path) -> None:
    sizes = []
    for quality in ("smaller", "balanced", "best"):
        assert upscale(source, tmp_path / quality, "--quality", quality).returncode == 0
        sizes.append((tmp_path / quality / "a.480p.mkv").stat().st_size)
    assert sizes == sorted(set(sizes))


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--codec", "h264", "--bits", "10"], "h264 has no 10-bit"),
        (["--codec", "mpeg2"], "--codec must be"),
        (["--bits", "12"], "--bits must be"),
        (["--container", "avi"], "--container must be"),
        (["--audio", "mp3"], "--audio must be"),
        (["--quality", "great"], "--quality must be"),
    ],
)
def test_what_cannot_work_is_refused_before_anything_runs(
    tmp_path: Path, source: Path, args: list[str], message: str
) -> None:
    result = upscale(source, tmp_path / "out", *args)
    assert result.returncode != 0
    assert message in result.stderr
    assert not (tmp_path / "out").exists()


def test_picture_subtitles_are_kept_in_mkv_and_refused_for_mp4(
    tmp_path: Path, pictured: Path
) -> None:
    refused = upscale(pictured, tmp_path, "--container", "mp4")
    assert refused.returncode != 0
    assert "use mkv" in refused.stderr
    assert "upscaling" not in refused.stdout
    assert list(tmp_path.iterdir()) == []
    assert upscale(pictured, tmp_path).returncode == 0
    kept = streams(tmp_path / "a.480p.mkv")
    assert kept["subtitle"]["codec_name"] == "hdmv_pgs_subtitle"


def test_an_hdr_source_is_refused(tmp_path: Path) -> None:
    hdr = tmp_path / "in" / "hdr.mkv"
    hdr.parent.mkdir()
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=128x96:rate=25:duration=0.2", "-pix_fmt",
           "yuv420p10le", "-c:v", "libx265", "-x265-params", "log-level=error:transfer=smpte2084",
           "-color_trc", "smpte2084", hdr)  # fmt: skip
    result = upscale(hdr, tmp_path / "out")
    assert result.returncode != 0
    assert "HDR" in result.stderr
    assert "upscaling" not in result.stdout


def test_encoders_are_tried_and_not_only_listed(tmp_path: Path) -> None:
    result = run("encoders")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "hevc 8 libx265 yes", "hevc 10 libx265 yes", "h264 8 libx264 yes",
        "av1 8 libsvtav1 yes", "av1 10 libsvtav1 yes",
        "av1-cpu 8 libsvtav1 yes", "av1-cpu 10 libsvtav1 yes",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("fails", "expected"),
    [
        ("*nvenc*", ["no", "no", "no", "no", "no", "yes", "yes"]),
        ("*av1_nvenc*", ["yes", "yes", "yes", "no", "no", "yes", "yes"]),
        ("nothing", ["yes", "yes", "yes", "yes", "yes", "yes", "yes"]),
    ],
    ids=["no card", "a card without AV1", "a card with AV1"],
)
def test_what_the_card_encodes_is_found_out_by_trying(
    tmp_path: Path, fails: str, expected: list[str]
) -> None:
    fake = tmp_path / "ffmpeg"
    fake.write_text(
        f'#!/bin/sh\ncase "$*" in *-encoders*) echo hevc_nvenc av1_nvenc ;; {fails}) exit 1 ;; esac\n'
    )
    fake.chmod(0o755)
    done = subprocess.run(
        [str(SCRIPT), "encoders"], capture_output=True, text=True, check=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "OPENUPSCALE_ENCODER": ""},
    )  # fmt: skip
    names = [
        "hevc_nvenc",
        "hevc_nvenc",
        "h264_nvenc",
        "av1_nvenc",
        "av1_nvenc",
        "libsvtav1",
        "libsvtav1",
    ]
    lines = [line.split() for line in done.stdout.splitlines()]
    assert [line[2] for line in lines] == names
    assert [line[3] for line in lines] == expected
