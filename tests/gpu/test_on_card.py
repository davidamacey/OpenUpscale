"""The route through the graphics card. Runs inside the runner image: scripts/gpu_tests.sh"""

import os
import subprocess
import sys
import weakref
from fractions import Fraction
from itertools import islice
from pathlib import Path

import av
import checks
import colour
import numpy as np
import on_card
import pytest
import torch
import upscale_frames as runner
import weights
from checked import Checked
from job import EngineOptions, Job

WIDTH, HEIGHT, FRAMES = 320, 240, 120
OPTIONS = EngineOptions(Path("/models"), Path("/engines"))


def clip(path: Path) -> Path:
    """No two pictures alike, and each says its number: bright and dark blocks along the top."""
    noise = np.random.default_rng(0)
    down, across = np.mgrid[0:HEIGHT, 0:WIDTH]
    with av.open(str(path), "w") as writer:
        stream = writer.add_stream("ffv1", rate=25)
        stream.width, stream.height, stream.pix_fmt = WIDTH, HEIGHT, "yuv420p"
        for number in range(FRAMES):
            picture = np.stack([down + number, across + 2 * number, down + across], -1) % 200 + 20
            picture = picture + noise.integers(-3, 4, picture.shape)
            for bit in range(8):
                picture[:32, bit * 40 : bit * 40 + 40] = 220 if number >> bit & 1 else 30
            frame = av.VideoFrame.from_ndarray(picture.astype(np.uint8), format="rgb24")
            writer.mux(stream.encode(frame))
        writer.mux(stream.encode(None))
    return path


def pictures(path: Path) -> list[np.ndarray]:
    """The brightness of every picture."""
    with av.open(str(path)) as reader:
        return [f.to_ndarray()[: f.height].astype(np.float32) for f in reader.decode(video=0)]


def number_of(picture: np.ndarray) -> int:
    height, width = picture.shape
    row = picture[height * 16 // HEIGHT]
    return sum((row[width * (bit * 40 + 20) // WIDTH] > 128) << bit for bit in range(8))


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    return float(10 * np.log10(255**2 / max(np.mean((a - b) ** 2), 1e-9)))


def run(job: Job, options: EngineOptions = OPTIONS) -> dict:
    return runner.upscale(on_card.OnCard(job, options))


# 482 is no multiple of 16: rows need padding for the encoder.
@pytest.mark.parametrize(("width", "height"), [(482, 362), (WIDTH, HEIGHT)])
def test_every_picture_reaches_the_encoder_whole_and_in_order(
    tmp_path: Path, width: int, height: int
) -> None:
    source = clip(tmp_path / "in.mkv")
    exact, coded = tmp_path / "exact.mkv", tmp_path / "coded.mkv"
    size = {"width": width, "height": height}
    run(Job(source, exact, "lanczos", lossless=True, **size))
    report = run(Job(source, coded, "lanczos", quality="8", **size))
    assert report["route"]["encode"] == "nvenc-gpu", report["encode_fell_back"]
    want, got = pictures(exact), pictures(coded)
    assert [number_of(p) for p in got] == list(range(FRAMES))
    assert got[0].shape == (height, width)
    assert min(psnr(a, b) for a, b in zip(want, got, strict=True)) > 38


@pytest.mark.parametrize(
    ("codec", "bits", "route"),
    [("hevc", 10, "nvenc-gpu"), ("h264", 8, "nvenc-gpu"), ("av1", 10, "nvenc-gpu"),
     ("av1-cpu", 10, "svtav1")],
)  # fmt: skip
def test_other_codecs_and_depths_hold_the_same_pictures(
    tmp_path: Path, codec: str, bits: int, route: str
) -> None:
    source = clip(tmp_path / "in.mkv")
    size = {"width": 482, "height": 362, "bits": bits}
    run(Job(source, tmp_path / "exact.mkv", "lanczos", lossless=True, **size))
    report = run(Job(source, tmp_path / "a.mkv", "lanczos", codec=codec, quality="8", **size))
    assert report["route"]["encode"] == route, report["encode_fell_back"]
    with av.open(str(tmp_path / "a.mkv")) as reader:
        video = reader.streams.video[0]
        kind = video.codec_context.codec.canonical_name
        # A card without AV1 writes HEVC.
        assert kind in {codec.removesuffix("-cpu"), "hevc" if codec == "av1" else codec}
        assert video.codec_context.pix_fmt == ("yuv420p" if bits == 8 else "yuv420p10le")
        assert video.codec_context.colorspace == 1
    want, got = pictures(tmp_path / "exact.mkv"), pictures(tmp_path / "a.mkv")
    # The brightness of 10 bits reaches four times as high.
    unit = 2 ** (bits - 8)
    assert max(p.max() for p in got) > 200 * unit
    assert min(psnr(a / unit, b / unit) for a, b in zip(want, got, strict=True)) > 38


def test_the_same_run_twice_gives_the_same_pictures(tmp_path: Path) -> None:
    source = clip(tmp_path / "in.mkv")
    made = []
    for name in ("a.mkv", "b.mkv"):
        run(Job(source, tmp_path / name, "lanczos", width=480, height=360, lossless=True))
        made.append(pictures(tmp_path / name))
    np.testing.assert_array_equal(*made)


@pytest.mark.parametrize("bits", [8, 10])
def test_grain_is_light_new_in_every_picture_and_the_same_in_the_next_run(
    tmp_path: Path, bits: int
) -> None:
    source = clip(tmp_path / "in.mkv")
    made = []
    for name, grain in (("plain", False), ("grainy", True), ("again", True)):
        file = tmp_path / f"{name}.mkv"
        run(Job(source, file, "lanczos", width=480, height=360, lossless=True, bits=bits, grain=grain))  # fmt: skip
        made.append(np.stack(pictures(file)) / 2 ** (bits - 8))
    plain, grainy, again = made
    np.testing.assert_array_equal(grainy, again)
    added = grainy - plain
    assert added.std(axis=(1, 2)) == pytest.approx([4] * FRAMES, abs=0.2)
    assert np.diff(added, axis=0).std(axis=(1, 2)) == pytest.approx([5.66] * (FRAMES - 1), abs=0.3)


def test_the_encoder_keeps_a_good_part_of_the_grain(tmp_path: Path) -> None:
    """Of grain as fine as a pixel, NVENC kept a twentieth at this quality."""
    source = clip(tmp_path / "in.mkv")
    made = {}
    for grain in (False, True):
        for lossless in (False, True):
            file = tmp_path / f"{grain}{lossless}.mkv"
            run(Job(source, file, "lanczos", width=960, height=720, lossless=lossless, grain=grain))
            made[grain, lossless] = np.stack(pictures(file)[:40])
    asked, got = (made[True, lossless] - made[False, lossless] for lossless in (True, False))
    assert (asked * got).sum() / (asked**2).sum() > 0.3


@pytest.mark.parametrize(("width", "height"), [(480, 360), (200, 150)])
def test_resize_matches_swscale(tmp_path: Path, width: int, height: int) -> None:
    source = clip(tmp_path / "in.mkv")
    target = tmp_path / "out.mkv"
    job = Job(source, target, "lanczos", width=width, height=height, matrix="bt709", lossless=True)
    run(job)
    with av.open(str(source)) as reader:
        frames = list(reader.decode(video=0))
    want = [
        f.reformat(width, height, "yuv420p", interpolation="LANCZOS").to_ndarray()[:height]
        for f in frames
    ]
    for a, b in zip(want, pictures(target), strict=True):
        assert psnr(a.astype(np.float32), b) > 45


def test_colour_on_the_card_equals_the_tested_maths() -> None:
    rng = np.random.default_rng(1)
    y, u, v = (
        rng.integers(0, 256, (h, w)).astype(np.float32) for h, w in [(48, 64), *[(24, 32)] * 2]
    )
    want = colour.to_rgb(np, y, u, v, "bt601")
    got = colour.to_rgb(torch, *(torch.from_numpy(p).cuda() for p in (y, u, v)), "bt601")
    np.testing.assert_allclose(got.cpu().numpy(), want, atol=1e-5)
    for a, b in zip(colour.to_nv12(np, want), colour.to_nv12(torch, got), strict=True):
        assert np.abs(b.cpu().numpy() - a).max() <= 1


def test_a_black_engine_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Black:
        route = "black"

        def __call__(self, rgb: torch.Tensor) -> torch.Tensor:
            return torch.zeros_like(rgb)

    monkeypatch.setattr(on_card, "make_engine", lambda *_: Black())
    with pytest.raises(RuntimeError, match="engine output is wrong"):
        run(Job(clip(tmp_path / "in.mkv"), tmp_path / "out.mkv", "span", width=640, height=480))


def test_an_engine_is_built_once_and_a_damaged_one_again(tmp_path: Path) -> None:
    source = clip(tmp_path / "in.mkv")
    options = EngineOptions(Path("/models"), tmp_path / "engines")

    def engine() -> tuple[Path, int]:
        report = run(Job(source, tmp_path / "out.mkv", "anime", width=640, height=480), options)
        assert report["route"]["model"] == "tensorrt-fp16-first2in32", report["model_fell_back"]
        assert report["check"]["passed"]
        (built,) = options.engines.glob("*/*.plan")
        return built, built.stat().st_mtime_ns

    built, first = engine()
    assert engine() == (built, first)
    built.write_bytes(b"not an engine")
    assert engine()[1] != first


def test_an_engine_with_wrong_pictures_gives_way_to_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = clip(tmp_path / "in.mkv")
    options = EngineOptions(Path("/models"), tmp_path / "engines")
    monkeypatch.setattr(checks, "MIN_PSNR", 200.0)
    for _ in range(2):
        report = run(Job(source, tmp_path / "out.mkv", "span", width=640, height=480), options)
        assert report["route"]["model"] == "torch-fp32"
        assert [reason.split(":")[0].split("-")[0] for reason in report["model_fell_back"]] == [
            "tensorrt",
            "torch",
        ]
        assert not list(options.engines.glob("*/*.plan"))
        assert len(pictures(tmp_path / "out.mkv")) == FRAMES


def drawn(path: Path, pattern: str, size: tuple[int, int], count: int) -> Path:
    """One of ffmpeg's own pictures, in every detail."""
    spec = f"{pattern}=size={size[0]}x{size[1]}:rate=25"
    with av.open(spec, format="lavfi") as made, av.open(str(path), "w") as writer:
        stream = writer.add_stream("ffv1", rate=25)
        stream.width, stream.height, stream.pix_fmt = *size, "yuv444p"
        for number, frame in enumerate(islice(made.decode(video=0), count)):
            picture = frame.reformat(format="yuv444p")
            picture.pts, picture.time_base = number, Fraction(1, 25)
            writer.mux(stream.encode(picture))
        writer.mux(stream.encode(None))
    return path


# TensorRT alone failed on this picture of ffmpeg's: saturated bars, digits and thin lines. The odd size is one that
# x2plus, which folds four pixels into one, has to fill up.
@pytest.mark.parametrize(
    ("name", "size", "count", "route"),
    [
        ("general", (320, 240), 50, "torch-fp16-after-tensorrt-fp32-first28"),
        ("x2plus", (640, 480), 20, "torch-fp16-after-tensorrt-fp32-first4"),
        ("x2plus", (321, 243), 20, "torch-fp16-after-tensorrt-fp32-first4"),
        ("x4plus", (320, 240), 10, "tensorrt-fp32"),
    ],
)
def test_the_fastest_engine_passes_on_hard_edges(
    tmp_path: Path, name: str, size: tuple[int, int], count: int, route: str
) -> None:
    source = drawn(tmp_path / "in.mkv", "testsrc", size, count)
    options = EngineOptions(Path("/models"), Path("/engines"), check=0)
    report = run(Job(source, tmp_path / "out.mkv", name, width=960, height=720), options)
    assert report["route"]["model"] == route, report["model_fell_back"]
    assert report["check"]["passed"]
    assert report["check"]["pictures"] == count


@pytest.mark.parametrize("name", ["webphoto", "anime6b"])
def test_a_model_made_for_photos_enlarges_a_video(tmp_path: Path, name: str) -> None:
    source = drawn(tmp_path / "in.mkv", "testsrc2", (720, 576), 10)
    made = {}
    for engine in ("lanczos", name):
        job = Job(source, tmp_path / f"{engine}.mkv", engine, 1440, 1152, lossless=True)
        report = run(job)
        assert report["frames"] == 10
        made[engine] = np.stack(pictures(job.target))
    assert made[name].shape == (10, 1152, 1440)
    # The same picture as the plain resize, and not simply that one.
    assert min(psnr(a, b) for a, b in zip(*made.values(), strict=True)) > 20
    assert np.abs(made[name] - made["lanczos"]).mean() > 0.3


def test_an_engine_makes_room_when_it_cannot_be_checked() -> None:
    """x4plus takes 13 GB while its engine is checked, and 7.6 without the engine: cards of 8 to 12 GB still work."""

    class Double:
        route = "double"

        def __call__(self, rgb: torch.Tensor) -> torch.Tensor:
            return rgb * 2

    engine = Double()
    alive = weakref.ref(engine)
    engines = [engine]
    del engine

    class Reference(Double):
        route = "reference"

        def __call__(self, rgb: torch.Tensor) -> torch.Tensor:
            if alive():
                raise torch.OutOfMemoryError("no room")
            return super().__call__(rgb)

    checked = Checked([("double", engines.pop)], Reference, 8)
    picture = torch.rand((1, 3, 16, 16), device="cuda")
    assert torch.equal(checked(picture), picture * 2)
    assert checked.route == "reference"
    assert checked.reasons == ["double: no room on the card to check it"]


def test_an_odd_size_is_no_reason_to_refuse_an_engine(tmp_path: Path) -> None:
    """It was: a row added for the engine changed the pixels at the edge by up to 131."""
    source = drawn(tmp_path / "in.mkv", "testsrc", (321, 243), 10)
    options = EngineOptions(Path("/models"), tmp_path / "engines", check=0)
    report = run(Job(source, tmp_path / "out.mkv", "span", width=642, height=486), options)
    assert report["route"]["model"] == "tensorrt-fp16", report["model_fell_back"]
    assert report["check"]["pictures"] == 10


def test_what_anime_cannot_do_alone_in_tensorrt_it_does_shared(tmp_path: Path) -> None:
    """Alone, TensorRT is off by up to 7 there, though not on drawn film. An engine store of its own, since a
    refusal is kept."""
    source = drawn(tmp_path / "in.mkv", "testsrc", (321, 243), 20)
    options = EngineOptions(Path("/models"), tmp_path / "engines", check=0)
    report = run(Job(source, tmp_path / "out.mkv", "anime", width=960, height=720), options)
    assert "tensorrt" in report["route"]["model"], report["model_fell_back"]
    assert report["check"]["passed"]
    # The refused engine may have done the first ones.
    assert report["check"]["pictures"] > 10


def test_loading_a_model_does_not_load_torchvision() -> None:
    """Which takes 2 seconds, for architectures that no model here has. Whoever needs it still gets the real one."""
    file = OPTIONS.models / weights.SPANDREL_WEIGHTS["anime"]
    code = (
        "import sys; from pathlib import Path; import weights; weights.load_model(Path(sys.argv[1]));"
        "assert not {'torchvision', 'torch._dynamo'} & sys.modules.keys();"
        "from torchvision.transforms.functional import rotate; assert callable(rotate)"
    )
    done = subprocess.run([sys.executable, "-c", code, str(file)], capture_output=True, text=True,
                          check=False, env={**os.environ, "PYTHONPATH": str(Path(weights.__file__).parent)})  # fmt: skip
    assert done.returncode == 0, done.stderr


def test_the_models_also_run_without_tensorrt(tmp_path: Path) -> None:
    report = run(
        Job(clip(tmp_path / "in.mkv"), tmp_path / "out.mkv", "anime", width=640, height=480),
        EngineOptions(Path("/models"), tmp_path / "file" / "none", tensorrt=False),
    )
    assert report["route"]["model"] == "torch-fp16-first2in32"


@pytest.mark.parametrize("name", ["anime", "x2plus"])
def test_the_first_stages_keep_every_digit_of_their_weights(name: str) -> None:
    file = OPTIONS.models / weights.SPANDREL_WEIGHTS[name]
    exact = weights.load_model(file).state_dict()
    lowered = weights.lower_precision(weights.load_model(file), 2).state_dict()
    kept = {key for key, value in lowered.items() if value.dtype == torch.float32}
    assert 0 < len(kept) < len(exact)
    assert all(torch.equal(lowered[key], exact[key]) for key in kept)
