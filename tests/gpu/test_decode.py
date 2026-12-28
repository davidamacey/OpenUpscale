"""Decoding on the graphics card. Runs inside the runner image: scripts/gpu_tests.sh"""

import subprocess
from pathlib import Path

import av
import numpy as np
import nvdec
import on_card
import pytest
import upscale_frames as runner
from job import Job
from test_on_card import FRAMES, HEIGHT, OPTIONS, WIDTH, number_of, pictures, psnr

GLOBAL_MOTION = Path(__file__).resolve().parents[1] / "fixtures" / "global_motion.avi"
SIZE = {"width": WIDTH, "height": HEIGHT}


def coded(path: Path, codec: str, **options: str) -> Path:
    """Moving pictures, each with its number in blocks along the top, in groups of 24."""
    if codec not in av.codecs_available:
        # The published worker has x264 and x265 only in the ffmpeg program.
        plain = coded(path.with_name("plain.mkv"), "ffv1")
        given = [word for name, value in options.items() for word in (f"-{name}", value)]
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", plain, "-c:v", codec, "-g", "24", "-bf", "2",
             *given, "-b:v", "2M", path],
            check=True,
        )  # fmt: skip
        return path
    noise = np.random.default_rng(0)
    down, across = np.mgrid[0:HEIGHT, 0:WIDTH]
    with av.open(str(path), "w") as writer:
        stream = writer.add_stream(codec, rate=25, options={"g": "24", "bf": "2", **options})
        stream.width, stream.height, stream.pix_fmt = WIDTH, HEIGHT, "yuv420p"
        stream.bit_rate = 2_000_000
        for number in range(FRAMES):
            picture = np.stack([down + number, across + 2 * number, down + across], -1) % 200 + 20
            picture = picture + noise.integers(-3, 4, picture.shape)
            for bit in range(8):
                picture[:32, bit * 40 : bit * 40 + 40] = 220 if number >> bit & 1 else 30
            frame = av.VideoFrame.from_ndarray(picture.astype(np.uint8), format="rgb24")
            writer.mux(stream.encode(frame))
        writer.mux(stream.encode(None))
    return path


def times(path: Path) -> list[int]:
    with av.open(str(path)) as reader:
        return [frame.pts for frame in reader.decode(video=0)]


def both(source: Path, folder: Path, **options: object) -> tuple[dict, list[Path]]:
    """The same file with the card free to decode, and with the CPU decoding."""
    made = [folder / "card.mkv", folder / "cpu.mkv"]
    reports = [
        runner.upscale_file(
            on_card.OnCard(job, OPTIONS),
            job,
        )
        for job in (
            Job(source, target, "lanczos", lossless=True, cpu_decode=why, **{**SIZE, **options})
            for target, why in zip(made, (None, "asked for"), strict=True)
        )
    ]
    assert reports[1]["route"]["decode"] == "cpu"
    assert reports[1]["decode_fell_back"] == "asked for"
    return reports[0], made


@pytest.mark.parametrize("codec", ["libx264", "libx265"])
def test_h264_and_hevc_are_decoded_exactly(tmp_path: Path, codec: str) -> None:
    report, made = both(coded(tmp_path / "in.mp4", codec), tmp_path)
    assert report["route"]["decode"] == "nvdec", report["decode_fell_back"]
    card, cpu = (pictures(path) for path in made)
    assert [number_of(picture) for picture in card] == list(range(FRAMES))
    np.testing.assert_array_equal(card, cpu)
    assert times(made[0]) == times(made[1])


@pytest.mark.parametrize("codec", ["mpeg4", "mpeg2video"])
def test_older_formats_are_decoded_closely(tmp_path: Path, codec: str) -> None:
    report, made = both(coded(tmp_path / "in.avi", codec), tmp_path)
    assert report["route"]["decode"] == "nvdec", report["decode_fell_back"]
    card, cpu = (pictures(path) for path in made)
    assert [number_of(picture) for picture in card] == list(range(FRAMES))
    assert min(psnr(a, b) for a, b in zip(card, cpu, strict=True)) >= nvdec.MIN_PSNR
    assert times(made[0]) == times(made[1])


def test_global_motion_never_reaches_the_card(tmp_path: Path) -> None:
    report, made = both(GLOBAL_MOTION, tmp_path, width=352, height=288)
    assert report["route"]["decode"] == "cpu"
    assert "global motion" in report["decode_fell_back"]
    np.testing.assert_array_equal(*(pictures(path) for path in made))


def test_global_motion_that_slips_through_is_caught_by_comparing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nvdec, "why_cpu", lambda _: None)
    report, _ = both(GLOBAL_MOTION, tmp_path, width=352, height=288)
    assert report["route"]["decode"] == "cpu"
    assert "dB from the CPU's" in report["decode_fell_back"]


def test_h264_that_is_only_close_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exact = nvdec.take

    def slightly_off(frame: av.VideoFrame) -> nvdec.CardFrame:
        taken = exact(frame)
        taken.y[0, 0] ^= 1
        return taken

    monkeypatch.setattr(nvdec, "take", slightly_off)
    report, _ = both(coded(tmp_path / "in.mp4", "libx264"), tmp_path)
    assert report["route"]["decode"] == "cpu"
    assert "picture 0" in report["decode_fell_back"]


def test_a_card_that_fails_in_the_middle_leaves_one_decoder_for_the_whole_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = coded(tmp_path / "in.mp4", "libx264")
    whole = nvdec.take
    monkeypatch.setattr(nvdec, "why_not", lambda job: job.cpu_decode)
    left = iter(range(70))

    def runs_out(frame: av.VideoFrame) -> nvdec.CardFrame:
        if next(left, None) is None:
            raise av.error.ExternalError(1, "no more surfaces")
        return whole(frame)

    monkeypatch.setattr(nvdec, "take", runs_out)
    report, made = both(source, tmp_path)
    assert report["frames"] == FRAMES
    assert report["route"]["decode"] == "cpu"
    assert "no more surfaces" in report["decode_fell_back"]
    np.testing.assert_array_equal(*(pictures(path) for path in made))


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_the_card_turns_pictures_against_the_clock(tmp_path: Path, turn: int) -> None:
    size = SIZE if turn == 180 else {"width": HEIGHT, "height": WIDTH}
    source = coded(tmp_path / "in.mp4", "libx264")
    _, made = both(source, tmp_path, turn=turn, **size)
    flat = tmp_path / "flat"
    flat.mkdir()
    _, straight = both(source, flat)
    for path, plain in zip(made, straight, strict=True):
        for a, b in zip(pictures(path), pictures(plain), strict=True):
            assert np.abs(a - np.rot90(b, turn // 90)).max() <= 1


def test_motion_repair_decodes_on_the_cpu_and_still_upscales_on_the_card(tmp_path: Path) -> None:
    source = coded(tmp_path / "in.mp4", "libx264")
    job = Job(source, tmp_path / "out.mkv", "lanczos", filters="bwdif=mode=send_field:parity=tff:deint=all",
              yields=2, cpu_decode=None, **SIZE)  # fmt: skip
    report = runner.upscale_file(on_card.OnCard(job, OPTIONS), job)
    assert report["frames"] == 2 * FRAMES
    assert report["route"]["decode"] == "cpu"
    assert "motion" in report["decode_fell_back"]
