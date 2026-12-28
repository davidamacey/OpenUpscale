#!/usr/bin/env python3
"""Refuse a worker image that holds what may not be passed on. docs/licences.md has the reasons.

It looks through every layer, since a file that a later layer deletes is still published. Two things fail it: a library or
package of NVIDIA's that is not on the list below, and GPL code that Python could load beside NVIDIA's libraries. A
licence text inside a library proves nothing: PyAV's own FFmpeg calls itself LGPL and is linked to x264 and x265.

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
# Never, whatever is in them.
FORBIDDEN_PATH = re.compile(
    r"(^|/)(tensorrt(_bindings|_libs|_cu\d[^/]*)?|nvvfx|nvidia_vfx[^/]*|comfyui|comfy|seedvr|nvidia/npp|libnvinfer[^/]*|libnvonnx[^/]*)(/|$)"
)
# Where Python loads from. Programs that are only run, such as /usr/bin/ffmpeg, may be GPL.
PYTHON_TREE = re.compile(r"(^|/)(site-packages|dist-packages)/|^(opt|app|usr/local)/")
GPL_CODE = (
    b"libx264.so", b"libx264-", b"libx265.so", b"libx265-", b"x265 [", b"libpostproc.so",
    b"libxvidcore", b"librubberband", b"libvidstab", b"--enable-gpl", b"--enable-nonfree", b"--enable-libx26",
)  # fmt: skip
# The FFmpeg program's libraries, of Ubuntu: Python has its own.
SYSTEM_FFMPEG = re.compile(rb"libav(codec\.so\.60|format\.so\.60|filter\.so\.9)\0")
# FFmpeg without x264 looks for "x264 - core %d" in the files it reads.
X264 = re.compile(rb"x264 - core \d")
GPL_LICENCE = re.compile(r"(?<![AL])GPL|(?<!Lesser )(?<!Affero )General Public License")
# A check that finds none of these looked at nothing.
EXPECTED = (
    "/torch/lib/libtorch_cuda.so",
    "opt/ffmpeg/lib/libavcodec.so",
    "opt/ffmpeg/share/source/ffmpeg-",
    "opt/ffmpeg/share/licenses/COPYING.LGPLv2.1",
    "LICENSE-EXCEPTION.md",
)
LOADS = """
import av, cv2, numpy, spandrel, timm, torch, torchvision
missing = {"hevc_nvenc", "h264_nvenc", "av1_nvenc", "libsvtav1", "ffv1", "rawvideo"} - av.codecs_available
if missing: raise SystemExit(f"PyAV lacks {missing}")
if found := {"libx264", "libx265"} & av.codecs_available: raise SystemExit(f"PyAV has {found}")
print(*{line.split()[-1] for line in open("/proc/self/maps") if ".so" in line}, sep="\\n")
"""


def _library(path: str) -> str:
    """libcudart of libcudart.45e7f3ed.so.12 and libcudart-256e6409.so.12.9.79."""
    name = PurePosixPath(path).name.partition(".so")[0]
    return re.sub(r"[-.][0-9a-f]{8}$", "", name)


def _package(path: str, data: bytes) -> Iterator[str]:
    about = HeaderParser().parsestr(data.decode(errors="replace"))
    name = (about["Name"] or "").lower().replace("_", "-")
    said = [about["License-Expression"], about["License"], *about.get_all("Classifier", [])]
    text = "\n".join(filter(None, said))
    if (name.startswith(("nvidia", "tensorrt")) or "NVIDIA" in text.upper().split("::")[0]) and (
        name not in PACKAGES and "Environment :: GPU :: NVIDIA" not in text
    ):
        yield f"{path}: NVIDIA's package {name} is not on the list of what may be passed on"
    short = "\n".join(line[:200] for line in said if line for line in line.splitlines()[:2])
    if GPL_LICENCE.search(short):
        yield f"{path}: {name} is under the GPL, and Python can load it"


def problems(path: str, data: bytes) -> Iterator[str]:
    """What is wrong with one file of the image."""
    if part := FORBIDDEN_PATH.search(path):
        # Once for a whole folder.
        yield f"{path[: part.end()].rstrip('/')}: must not be in the image"
        return
    if path.endswith(".dist-info/METADATA"):
        yield from _package(path, data)
    name = PurePosixPath(path).name
    if NVIDIA_LIBRARY.match(name) and ".so" in name:
        library = _library(path)
        if library not in LIBRARIES and not CUDNN.fullmatch(library):
            yield f"{path}: no licence we read names {library} as distributable"
    if PYTHON_TREE.search(path) and data.startswith(b"\x7fELF"):
        found = [mark.decode() for mark in GPL_CODE if mark in data]
        if X264.search(data):
            found.append("x264")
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
            seen.update(part for part in EXPECTED if part in path)
            if member.isfile():
                wrong += problems(path, files.extractfile(member).read())
            elif FORBIDDEN_PATH.search(path):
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
