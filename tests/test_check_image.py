"""The check of what the published worker image holds, on small images made here. No Docker."""

from __future__ import annotations

import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/release"))
import check_image

SITE = "opt/venv/lib/python3.12/site-packages"
ELF = b"\x7fELF.."
NV = "opt/nvidia"
TRT = f"{NV}/tensorrt_libs"
# NVIDIA's parts, where nothing finds them until their terms are accepted.
NVIDIA_PARTS = {
    f"{TRT}/libnvinfer.so.11": ELF,
    f"{TRT}/libnvinfer_plugin.so.11": ELF,
    f"{TRT}/libnvonnxparser.so.11": ELF,
    f"{TRT}/libnvinfer_builder_resource_sm90.so.11.5.0": ELF,
    f"{TRT}/libnvinfer_builder_resource_ptx.so.11.5.0": ELF,
    f"{NV}/tensorrt_bindings/tensorrt.so": ELF,
    f"{NV}/tensorrt_cu12_libs-11.5.0.63.dist-info/METADATA": b"Name: tensorrt_cu12_libs\nLicense: Proprietary\n",
    f"{NV}/tensorrt_cu12_libs-11.5.0.63.dist-info/licenses/LICENSE.txt": b"terms",
    f"{NV}/tensorrt_cu12_bindings-11.5.0.63.dist-info/METADATA": b"Name: tensorrt_cu12_bindings\nLicense: Proprietary\n",
    f"{NV}/nvvfx/__init__.py": b"",
    f"{NV}/nvvfx/libs/libVideoFX.so": ELF,
    f"{NV}/nvvfx/libs/libNVCVImage.so": ELF,
    f"{NV}/nvvfx/libs/libnvidia-ngx-vsr.so.1.8.3": ELF,
    f"{NV}/nvvfx/libs/libcudnn.so.9": ELF,
    f"{NV}/nvidia_vfx.libs/libcudart-256e6409.so.12.9.79": ELF,
    f"{NV}/nvidia_vfx-0.2.1.0.dist-info/METADATA": b"Name: nvidia-vfx\nLicense: LicenseRef-NvidiaProprietary\n",
    f"{NV}/nvidia_vfx-0.2.1.0.dist-info/licenses/packaging/NVIDIA-Software-License-Agreement-2025.05.05.pdf": b"%PDF",
    f"{NV}/nvidia/npp/lib/libnppc.so.12": ELF,
    f"{NV}/nvidia_npp_cu12-12.4.1.87.dist-info/METADATA": b"Name: nvidia-npp-cu12\nLicense: LicenseRef-NVIDIA-Proprietary\n",
    f"{NV}/nvidia_npp_cu12-12.4.1.87.dist-info/licenses/License.txt": b"terms",
}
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
    "usr/share/doc/openupscale/NOTICE": b"text",
    # The reader of HEIC, and what its licence asks for beside it.
    "opt/heif/lib/libheif.so.1": ELF + b"libde265.so\0",
    "opt/heif/lib/libde265.so.1": ELF,
    "opt/heif/share/source/libheif-1.23.7.tar.gz": b"source",
    "opt/heif/share/source/libde265-1.1.3.tar.gz": b"source",
    "opt/heif/share/licenses/libheif.txt": b"text",
    "opt/heif/share/licenses/libde265.txt": b"text",
    # A program of its own, which Python runs and does not load.
    "usr/bin/ffmpeg": ELF + b"libavcodec.so.60\0--enable-gpl",
    "usr/lib/x86_64-linux-gnu/libx264.so.164": ELF + b"x264 - core 164",
    **NVIDIA_PARTS,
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
        (f"{NV}/comfy/x.py", b"", "must not be"),
        # For engines that run on Windows.
        (f"{TRT}/libnvinfer_builder_resource_win_sm90.so.11.5.0", ELF, "must not be"),
        # Allowed in their own folder only, and nothing beside them there.
        (f"{SITE}/nvvfx/libs/libVideoFX.so", ELF, "must not be"),
        (f"{TRT}/libnvinfer_new.so.11", ELF, "names libnvinfer_new"),
        (f"{NV}/nvvfx/libs/libnvdlaext.so", ELF, "names libnvdlaext"),
        (f"{NV}/tensorrt_cu12-11.5.0.63.dist-info/METADATA", b"Name: tensorrt-cu12\n", "must not be"),
        (f"{NV}/nvidia_new-1.dist-info/METADATA", b"Name: nvidia-new\n", "not on the list"),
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


@pytest.mark.parametrize(
    "part", ["libnvinfer.so", "libVideoFX.so", "libnppc.so", "nvidia_vfx-", "LICENSE.txt"]
)
def test_an_image_without_a_part_or_its_terms_is_refused(part: str) -> None:
    without = {
        path: data for path, data in GOOD.items() if not (path.startswith(NV) and part in path)
    }
    assert any("nothing like" in line for line in found(without))


@pytest.mark.parametrize(
    "part",
    [
        "lib/libheif.so",
        "lib/libde265.so",
        "source/libheif-",
        "source/libde265-",
        "licenses/libheif.txt",
        "licenses/libde265.txt",
    ],
)
def test_an_image_without_the_heic_reader_or_its_source_is_refused(part: str) -> None:
    folder = "opt/heif" if part.startswith("lib/") else "opt/heif/share"
    without = {path: data for path, data in GOOD.items() if not path.startswith(f"{folder}/{part}")}
    assert len(without) == len(GOOD) - 1
    (only,) = found(without)
    assert "nothing like" in only


@pytest.mark.parametrize(
    ("info", "why"),
    [
        ({"HEIF": "x265 HEVC encoder", "AVIF": "", "decoders": {"libde265": ""}}, "encoder"),
        ({"HEIF": "", "AVIF": "AOM encoder", "decoders": {"libde265": ""}}, "encoder"),
        ({"HEIF": "", "AVIF": "", "decoders": {}}, "no HEVC decoder"),
        ({"HEIF": "", "AVIF": "", "decoders": {"libde265": ""}}, ""),
    ],
)
def test_the_heic_reader_of_an_image_decodes_and_cannot_encode(
    tmp_path: Path, info: dict, why: str
) -> None:
    # Stand-ins for the two modules that only the image has.
    (tmp_path / "pillow_heif.py").write_text(f"def libheif_info():\n    return {info!r}\n")
    (tmp_path / "pyvips.py").write_text("")
    done = subprocess.run(
        [sys.executable, "-c", check_image.READS_PHOTOS], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert (done.returncode != 0) == bool(why), done.stderr
    assert why in done.stderr
    assert check_image.READS_PHOTOS in check_image.LOADS


def test_a_check_that_saw_too_little_fails() -> None:
    assert any("libtorch_cuda" in line for line in found({"etc/hosts": b""}))
    assert found(GOOD, count=2) == ["only 1 of 2 layers could be read"]
