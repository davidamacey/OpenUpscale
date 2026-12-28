"""The check of what the published worker image holds, on small images made here. No Docker."""

from __future__ import annotations

import io
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/release"))
import check_image

SITE = "opt/venv/lib/python3.12/site-packages"
ELF = b"\x7fELF.."
# What every whole image has.
GOOD = {
    f"{SITE}/torch/lib/libtorch_cuda.so": ELF + b"libcudart.so.12\0",
    f"{SITE}/nvidia/cublas/lib/libcublas.so.12": ELF,
    f"{SITE}/nvidia/cudnn/lib/libcudnn_adv.so.9": ELF,
    f"{SITE}/torchvision.libs/libcudart.45e7f3ed.so.12": ELF,
    f"{SITE}/guessit-4.5.5.dist-info/METADATA": b"Name: guessit\nLicense-Expression: LGPL-3.0-or-later\n",
    "opt/ffmpeg/lib/libavcodec.so.63": ELF
    + b"libdav1d --enable-libsvtav1 x264 - core %d\0x264 - core 0000",
    f"{SITE}/opencv_python_headless.libs/libavcodec-156beeea.so.62": ELF
    + b"libavutil-ec54c519.so.60\0",
    "app/runner/tensorrt_engine.py": b"",
    "opt/ffmpeg/share/source/ffmpeg-9.0.2.tar.xz": b"source",
    "opt/ffmpeg/share/licenses/COPYING.LGPLv2.1": b"text",
    "usr/share/doc/openupscale/LICENSE-EXCEPTION.md": b"text",
    # A program of its own, which Python runs and does not load.
    "usr/bin/ffmpeg": ELF + b"libavcodec.so.60\0--enable-gpl",
    "usr/lib/x86_64-linux-gnu/libx264.so.164": ELF + b"x264 - core 164",
}


def packed(files: dict[str, bytes]) -> bytes:
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w") as tar:
        for name, data in files.items():
            about = tarfile.TarInfo(name)
            about.size = len(data)
            tar.addfile(about, io.BytesIO(data))
    return made.getvalue()


def found(*layers: dict[str, bytes], count: int | None = None) -> list[str]:
    saved = {f"blobs/sha256/{n:064x}": packed(files) for n, files in enumerate(layers)}
    saved["blobs/sha256/" + "f" * 64] = b'{"architecture": "amd64"}'
    saved["manifest.json"] = b"[]"
    return check_image.check(io.BytesIO(packed(saved)), count or len(layers))


def test_a_good_image_passes() -> None:
    assert found(GOOD) == []


@pytest.mark.parametrize(
    ("path", "data", "why"),
    [
        (f"{SITE}/tensorrt_libs/libnvinfer.so.11", ELF, "must not be"),
        (f"{SITE}/nvvfx/__init__.py", b"", "must not be"),
        (f"{SITE}/nvidia/npp/lib/libnppc.so.12", ELF, "must not be"),
        ("opt/comfyui/LICENSE", b"", "must not be"),
        ("somewhere/libnppc.so.12", ELF, "names libnppc as distributable"),
        (f"{SITE}/nvidia/cuda_cupti/lib/libnvperf_host.so", ELF, "names libnvperf_host"),
        (f"{SITE}/nvidia_new-1.dist-info/METADATA", b"Name: nvidia-new\n", "not on the list"),
        (f"{SITE}/x-1.dist-info/METADATA", b"Name: x\nLicense: GPL-3.0\n", "under the GPL"),
        # PyAV's own wheel: its FFmpeg says that it is under the LGPL.
        (f"{SITE}/av.libs/libavcodec-d61378e8.so.63", ELF + b"libx264-d6533a8d.so.165\0LGPL version 3", "GPL code"),
        (f"{SITE}/av.libs/libx265-eebb7db1.so.217", ELF + b"x265 (build %d) - H.265/HEVC codec - Copyright", "GPL code"),
        (f"{SITE}/some/_static.so", ELF + b"x264 - core %d%s - H.264/MPEG-4 AVC codec - Copyleft", "GPL code"),
        (f"{SITE}/triton/backends/nvidia/lib/cupti/libnvperf_host.so", ELF, "names libnvperf_host"),
        (f"{SITE}/av/_core.abi3.so", ELF + b"libavcodec.so.60\0", "Ubuntu's FFmpeg"),
        ("opt/ffmpeg/lib/libavutil.so.61", ELF + b"--enable-gpl", "GPL code"),
    ],
)  # fmt: skip
def test_what_may_not_be_passed_on_is_found(path: str, data: bytes, why: str) -> None:
    (only,) = found({**GOOD, path: data})
    assert path.startswith(only.partition(":")[0])
    assert why in only


def test_a_file_that_a_later_layer_deletes_is_found() -> None:
    bad = {f"{SITE}/tensorrt_libs/libnvinfer.so.11": ELF}
    gone = {f"{SITE}/tensorrt_libs/.wh.libnvinfer.so.11": b""}
    assert any("tensorrt_libs" in line for line in found({**GOOD, **bad}, gone))


def test_a_check_that_saw_too_little_fails() -> None:
    assert any("libtorch_cuda" in line for line in found({"etc/hosts": b""}))
    assert found(GOOD, count=2) == ["only 1 of 2 layers could be read"]
