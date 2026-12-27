"""The runner's colour maths against zimg (ffmpeg's zscale), on bars and on a detailed picture."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from colour import to_nv12, to_rgb

WIDTH, HEIGHT = 320, 240
SOURCES = ["smptebars", "testsrc2", "mandelbrot"]


def ffmpeg(*args: object, data: bytes | None = None) -> np.ndarray:
    """Run ffmpeg to raw video on stdout."""
    command = ["ffmpeg", "-v", "error", *map(str, args), "-frames:v", "1", "-f", "rawvideo", "-"]
    result = subprocess.run(command, input=data, capture_output=True, check=True)
    return np.frombuffer(result.stdout, np.uint8)


def raw(pixel_format: str) -> list[object]:
    return ["-f", "rawvideo", "-pix_fmt", pixel_format, "-s", f"{WIDTH}x{HEIGHT}", "-i", "-"]


def picture(source: str, pixel_format: str) -> bytes:
    size = f"{source}=size={WIDTH}x{HEIGHT}"
    return ffmpeg("-f", "lavfi", "-i", size, "-pix_fmt", pixel_format).tobytes()


def planes(yuv: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    flat = np.frombuffer(yuv, np.uint8).astype(np.float32)
    y, u, v = np.split(flat, [WIDTH * HEIGHT, WIDTH * HEIGHT * 5 // 4])
    half = (HEIGHT // 2, WIDTH // 2)
    return y.reshape(HEIGHT, WIDTH), u.reshape(half), v.reshape(half)


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize(("matrix", "zimg"), [("bt601", "170m"), ("bt709", "709")])
@pytest.mark.parametrize("full_range", [False, True])
def test_yuv_to_rgb_matches_zimg(source: str, matrix: str, zimg: str, full_range: bool) -> None:
    yuv = picture(source, "yuv420p")
    reach = "full" if full_range else "limited"
    convert = (
        f"zscale=matrixin={zimg}:rangein={reach}:chromalin=left:matrix=gbr:range=full:dither=none"
    )
    want = ffmpeg(*raw("yuv420p"), "-vf", f"{convert},format=gbrp", data=yuv)
    g, b, r = want.reshape(3, HEIGHT, WIDTH).astype(int)
    got = np.round(to_rgb(np, *planes(yuv), matrix, full_range) * 255).astype(int)
    assert np.abs(got - np.stack([r, g, b])).max() <= 1


@pytest.mark.parametrize("source", SOURCES)
def test_rgb_to_bt709_matches_zimg(source: str) -> None:
    rgb = picture(source, "gbrp")
    convert = "zscale=matrixin=gbr:rangein=full:matrix=709:range=limited:chromal=left:dither=none"
    want = ffmpeg(*raw("gbrp"), "-vf", f"{convert},format=yuv420p", data=rgb)
    y, u, v = planes(want.tobytes())
    g, b, r = np.frombuffer(rgb, np.uint8).reshape(3, HEIGHT, WIDTH).astype(np.float32) / 255
    got_y, got_uv = to_nv12(np, np.stack([r, g, b]))
    assert np.abs(got_y - y).max() <= 1
    difference = np.abs(got_uv - np.stack([u, v], -1))
    # zimg weighs four lines and this two, which shows only where the colour changes from line to line.
    assert np.percentile(difference, 90) <= 1
    if source == "smptebars":
        assert np.percentile(difference, 99) <= 2


def test_white_and_black_stay_white_and_black() -> None:
    rgb = np.concatenate([np.zeros((3, 4, 4)), np.ones((3, 4, 4))], 2)
    y, uv = to_nv12(np, rgb)
    assert set(y[:, :4].ravel()) == {16}
    assert set(y[:, 4:].ravel()) == {235}
    assert set(uv.ravel()) == {128}
    y, uv = to_nv12(np, rgb, bits=10)
    assert (set(y.ravel()), set(uv.ravel())) == ({64, 940}, {512})


def test_grain_does_not_wrap_around_at_the_ends_of_the_scale() -> None:
    rgb = np.zeros((3, 4, 4))
    for bits, top in ((8, 255), (10, 1023)):
        assert to_nv12(np, rgb, bits, grain=-30.0)[0].min() == 0
        assert to_nv12(np, rgb + 1, bits, grain=30.0)[0].max() == top
