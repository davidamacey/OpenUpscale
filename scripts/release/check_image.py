#!/usr/bin/env python3
"""Refuse a worker image that holds what may not be passed on. docs/licences.md has the reasons.

It looks through every layer, since a file that a later layer deletes is still published. Two things fail it: a library or
package of NVIDIA's that is not on the lists below, and GPL code that Python could load beside NVIDIA's libraries. A
licence text inside a library proves nothing: PyAV's own FFmpeg calls itself LGPL and is linked to x264 and x265.

TensorRT, NPP and nvidia-vfx are allowed in /opt/nvidia only, where nothing finds them until NVIDIA's terms are accepted
(runner/nvidia_parts.py), and with their licence texts.

Usage: scripts/release/check_image.py <image>
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tarfile
from email.parser import HeaderParser
from pathlib import PurePosixPath
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

# NVIDIA's libraries that its licences name as distributable inside an application.
CUDA_ATTACHMENT_A = {
    "libcublas", "libcublasLt", "libcudart", "libcufft", "libcufftw", "libcufile", "libcufile_rdma", "libcupti",
    "libcurand", "libcusolver", "libcusolverMg", "libcusparse", "libnvJitLink", "libnvToolsExt", "libnvblas",
    "libnvjpeg", "libnvrtc", "libnvrtc-builtins",
}  # fmt: skip
LIBRARIES = {
    **dict.fromkeys(CUDA_ATTACHMENT_A, "CUDA Toolkit EULA, Attachment A"),
    "libcusparseLt": "cuSPARSELt supplement, section 2",
    "libnccl": "BSD-3-Clause",
    "libnvshmem_host": "NVSHMEM 3.4.5 supplement, section 2",
    "libcvcuda": "Apache-2.0",
    "libnvcv_types": "Apache-2.0",
}
CUDNN = re.compile(r"libcudnn(_\w+)?")
PACKAGES = {
    "cvcuda-cu12", "nvidia-ml-py", "nvidia-cudnn-cu12", "nvidia-cusparselt-cu12", "nvidia-nccl-cu12",
    "nvidia-nvjitlink-cu12", "nvidia-nvshmem-cu12",
    *(f"nvidia-{name}-cu12" for name in ("cublas", "cuda-cupti", "cuda-nvrtc", "cuda-runtime", "cufft", "cufile",
                                         "curand", "cusolver", "cusparse")),
}  # fmt: skip
NVIDIA_LIBRARY = re.compile(
    r"lib(nv(?!me)|NVCV|VideoFX|npp|nccl|cvcuda|cu(da|dnn|blas|fft|file|pti|rand|solver|sparse|tensor|dss|lass))"
)
# Never, whatever is in them. The last are TensorRT's files for engines that run on Windows.
NEVER_PATH = re.compile(r"(^|/)(comfyui|comfy|seedvr|libnvinfer_builder_resource_win_[^/]*)(/|$)")
# TensorRT, NPP and nvidia-vfx: in their own folders below /opt/nvidia, and nowhere else.
PARTS = "opt/nvidia/"
PART_PATH = re.compile(
    r"opt/nvidia/(tensorrt_libs|tensorrt_bindings|tensorrt_cu12_(libs|bindings)-[^/]+\.dist-info|nvvfx|nvidia_vfx\.libs"
    r"|nvidia_vfx-[^/]+\.dist-info|nvidia/npp|nvidia_npp_cu12-[^/]+\.dist-info)(/|$)"
)
NVIDIA_PATH = re.compile(
    r"(^|/)(tensorrt(_bindings|_libs|_cu\d[^/]*)?|nvvfx|nvidia_vfx[^/]*|nvidia/npp|libnvinfer[^/]*|libnvonnx[^/]*)(/|$)"
)
PART_PACKAGES = {"nvidia-npp-cu12", "nvidia-vfx", "tensorrt-cu12-libs", "tensorrt-cu12-bindings"}
# The libraries of each of those folders.
PART_LIBRARIES = {
    "tensorrt_libs": r"libnvinfer|libnvinfer_plugin|libnvonnxparser|libnvinfer_builder_resource_(ptx|sm\d+)",
    "nvidia/npp/lib": r"libnpp[a-z]+",
    "nvidia_vfx.libs": r"libcudart",
    "nvvfx/libs": r"libNVCVImage|libVideoFX(Local)?|libcudnn|libnpp[a-z]+|libnvngxruntime|libnvidia-ngx-(vsr|truehdr)"
    r"|libnvVFX(TrueHDR|VideoFrameGeneration|VideoSuperRes)",
}
# Where Python loads from. Programs that are only run, such as /usr/bin/ffmpeg, may be GPL.
PYTHON_TREE = re.compile(r"(^|/)(site-packages|dist-packages)/|^(opt|app|usr/local)/")
# The two sentences are in x264 and x265 themselves. "x264 - core" is also in an FFmpeg that only reads such files.
GPL_CODE = (
    b"libx264.so", b"libx264-", b"libx265.so", b"libx265-",
    b"H.264/MPEG-4 AVC codec - Copy", b"H.265/HEVC codec - Copy", b"libpostproc.so",
    b"libxvidcore", b"librubberband", b"libvidstab", b"--enable-gpl", b"--enable-nonfree", b"--enable-libx26",
)  # fmt: skip
# The FFmpeg program's libraries, of Ubuntu: Python has its own.
SYSTEM_FFMPEG = re.compile(rb"libav(codec\.so\.60|format\.so\.60|filter\.so\.9)\0")
GPL_LICENCE = re.compile(r"(?<![AL])GPL|(?<!Lesser )(?<!Affero )General Public License")
# A check that finds none of these looked at nothing, or the image lacks a part or its terms.
EXPECTED = (
    r"/torch/lib/libtorch_cuda\.so",
    r"opt/ffmpeg/lib/libavcodec\.so",
    r"opt/ffmpeg/share/source/ffmpeg-",
    r"opt/ffmpeg/share/licenses/COPYING\.LGPLv2\.1",
    r"usr/share/doc/openupscale/NOTICE",
    r"opt/nvidia/tensorrt_libs/libnvinfer\.so",
    r"opt/nvidia/nvvfx/libs/libVideoFX\.so",
    r"opt/nvidia/nvidia/npp/lib/libnppc\.so",
    r"opt/nvidia/tensorrt_cu12_libs-[^/]+/licenses/LICENSE\.txt",
    r"opt/nvidia/nvidia_vfx-[^/]+/licenses/",
    r"opt/nvidia/nvidia_npp_cu12-[^/]+/licenses/",
    # The reader of HEIC, with what the LGPL asks for beside it.
    r"opt/heif/lib/libheif\.so",
    r"opt/heif/lib/libde265\.so",
    r"opt/heif/share/source/libheif-",
    r"opt/heif/share/source/libde265-",
    r"opt/heif/share/licenses/libheif\.txt",
    r"opt/heif/share/licenses/libde265\.txt",
)
# HEIC is read and never written: an HEVC encoder would be x265, which is GPL.
READS_PHOTOS = """
import pillow_heif, pyvips
heif = pillow_heif.libheif_info()
if found := heif["HEIF"] or heif["AVIF"]: raise SystemExit(f"libheif has an encoder: {found}")
if "libde265" not in heif["decoders"]: raise SystemExit("libheif has no HEVC decoder")
"""
LOADS = (
    READS_PHOTOS
    + """
from importlib.util import find_spec
if any(map(find_spec, ("tensorrt_bindings", "nvvfx"))): raise SystemExit("NVIDIA's parts are found before a yes")
import av, cv2, numpy, spandrel, timm, torch, torchvision
missing = {"hevc_nvenc", "h264_nvenc", "av1_nvenc", "libsvtav1", "ffv1", "rawvideo"} - av.codecs_available
if missing: raise SystemExit(f"PyAV lacks {missing}")
if found := {"libx264", "libx265"} & av.codecs_available: raise SystemExit(f"PyAV has {found}")
print(*{line.split()[-1] for line in open("/proc/self/maps") if ".so" in line}, sep="\\n")
"""
)


def _library(path: str) -> str:
    """libcudart of libcudart.45e7f3ed.so.12 and libcudart-256e6409.so.12.9.79."""
    name = PurePosixPath(path).name.partition(".so")[0]
    return re.sub(r"[-.][0-9a-f]{8}$", "", name)


def _package(path: str, data: bytes) -> Iterator[str]:
    about = HeaderParser().parsestr(data.decode(errors="replace"))
    name = (about["Name"] or "").lower().replace("_", "-")
    said = [about["License-Expression"], about["License"], *about.get_all("Classifier", [])]
    text = "\n".join(filter(None, said))
    if (
        (name.startswith(("nvidia", "tensorrt")) or "NVIDIA" in text.upper().split("::")[0])
        and (name not in PACKAGES and "Environment :: GPU :: NVIDIA" not in text)
        and not (name in PART_PACKAGES and PART_PATH.match(path))
    ):
        yield f"{path}: NVIDIA's package {name} is not on the list of what may be passed on"
    short = "\n".join(line[:200] for line in said if line for line in line.splitlines()[:2])
    if GPL_LICENCE.search(short):
        yield f"{path}: {name} is under the GPL, and Python can load it"


def forbidden(path: str) -> re.Match[str] | None:
    """The part of a path that must not be in the image."""
    if part := NEVER_PATH.search(path):
        return part
    return None if PART_PATH.match(path) else NVIDIA_PATH.search(path)


def _part_library(path: str, library: str) -> bool:
    folder = path.removeprefix(PARTS).rpartition("/")[0]
    allowed = PART_LIBRARIES.get(folder) if path.startswith(PARTS) else None
    return bool(allowed and re.fullmatch(allowed, library))


def problems(path: str, data: bytes) -> Iterator[str]:
    """What is wrong with one file of the image."""
    if part := forbidden(path):
        # Once for a whole folder.
        yield f"{path[: part.end()].rstrip('/')}: must not be in the image"
        return
    if path.endswith(".dist-info/METADATA"):
        yield from _package(path, data)
    name = PurePosixPath(path).name
    if NVIDIA_LIBRARY.match(name) and ".so" in name:
        library = _library(path)
        allowed = (
            _part_library(path, library)
            if PART_PATH.match(path)
            else library in LIBRARIES or CUDNN.fullmatch(library)
        )
        if not allowed:
            yield f"{path}: no licence we read names {library} as distributable"
    if PYTHON_TREE.search(path) and data.startswith(b"\x7fELF"):
        found = [mark.decode() for mark in GPL_CODE if mark in data]
        if SYSTEM_FFMPEG.search(data):
            found.append("Ubuntu's FFmpeg")
        if found:
            yield f"{path}: GPL code that Python can load ({', '.join(found)})"


def look_through(layer: IO[bytes]) -> tuple[list[str], set[str]]:
    """The problems of one layer, and the files that a whole check has to come across."""
    wrong, seen = [], set()
    with tarfile.open(fileobj=layer, mode="r|*") as files:
        for member in files:
            path = member.name.removeprefix("./")
            seen.update(part for part in EXPECTED if re.search(part, path))
            if member.isfile():
                wrong += problems(path, files.extractfile(member).read())
            elif forbidden(path):
                wrong += problems(path, b"")
    return wrong, seen


def check(saved: IO[bytes], layers: int) -> list[str]:
    """saved: what `docker save` writes."""
    wrong: list[str] = []
    seen: set[str] = set()
    count = 0
    with tarfile.open(fileobj=saved, mode="r|") as outer:
        for member in outer:
            # The other files are small descriptions in JSON.
            if not member.isfile() or not re.search(
                r"(^blobs/sha256/\w+|layer\.tar)$", member.name
            ):
                continue
            blob = outer.extractfile(member)
            try:
                its, found = look_through(blob)
            except tarfile.ReadError:
                continue
            count += 1
            wrong += its
            seen |= found
    if count < layers:
        wrong.append(f"only {count} of {layers} layers could be read")
    wrong += [f"nothing like {part} is in the image" for part in EXPECTED if part not in seen]
    return wrong


def loaded(image: str) -> Iterable[str]:
    """What a Python that has loaded everything holds."""
    done = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python", image, "-c", LOADS],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if done.returncode:
        yield f"loading the libraries failed: {done.stderr.strip()[-500:]}"
    for path in done.stdout.split():
        if re.search(r"^/usr/lib/.*lib(av|sw|x26|postproc)", path):
            yield f"{path}: Python loads a library of the ffmpeg program"


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("usage: scripts/release/check_image.py <image>\n")
        return 2
    image = sys.argv[1]
    about = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{json .RootFS.Layers}}"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    with subprocess.Popen(["docker", "save", image], stdout=subprocess.PIPE) as saving:
        # A layer that adds nothing may be saved once for several.
        wrong = check(saving.stdout, len(set(json.loads(about.stdout))))
    if saving.returncode:
        wrong.append(f"docker save ended with {saving.returncode}")
    wrong += loaded(image)
    for line in dict.fromkeys(wrong):
        sys.stderr.write(f"refused: {line}\n")
    if not wrong:
        sys.stdout.write(f"ok: {image} holds only what may be passed on\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
