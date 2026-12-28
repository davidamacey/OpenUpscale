#!/usr/bin/env python3
"""NVIDIA's parts that the image from Docker Hub leaves out: TensorRT, NPP and nvidia-vfx.

It is not clear that they may be passed on (docs/licences.md). So this downloads them from NVIDIA to the user's own machine,
once, and only with NVIDIA_LICENSE_ACCEPTED=yes. In an image that was built on the machine they are there from the
beginning, and nothing is downloaded. Without them the other models run in PyTorch, and vsr and vsr-ultra do not run.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import logging
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import urllib.request
from importlib.util import find_spec
from pathlib import Path

LOG = logging.getLogger("openupscale.nvidia")
REQUIREMENTS = Path(__file__).with_name("nvidia-requirements.txt")
SETTING = "NVIDIA_LICENSE_ACCEPTED"
INDEX = "https://pypi.nvidia.com"
# Installs the wheels and checks their sums. Not in the image: its bundled libraries have known vulnerabilities.
PIP = (
    "https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/"
    "pip-26.3.1-py3-none-any.whl"
)
PIP_SHA256 = "5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb"
TIMEOUT_S = 60
# Unpacked, with room for the download beside it.
NEEDS_GB = 14
SEEDVR = Path("/opt/seedvr/bin/python")
VSR = ("vsr", "vsr-ultra")
SEEDVR_ENGINES = ("seedvr2-3b", "seedvr2-7b")


def built_in() -> bool:
    return all(find_spec(name) for name in ("tensorrt_bindings", "nvvfx"))


def accepted() -> bool:
    return os.environ.get(SETTING) == "yes"


def store() -> Path:
    """Beside the engines that TensorRT makes with them: a folder of the user's that every worker shares."""
    return Path(os.environ.get("ENGINE_CACHE_DIR", "/engines")) / "nvidia-parts"


def folder() -> Path:
    """One for each list of releases, so that an update takes its own."""
    return store() / hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()[:16]


def _pip(into: Path) -> Path:
    with urllib.request.urlopen(PIP, timeout=TIMEOUT_S) as answer:
        data = answer.read()
    if hashlib.sha256(data).hexdigest() != PIP_SHA256:
        raise ValueError(f"{PIP} is not the file it was")
    wheel = into / PIP.rpartition("/")[2]
    wheel.write_bytes(data)
    return wheel


def _install(target: Path, work: Path) -> None:
    subprocess.run(
        [sys.executable, f"{_pip(work)}/pip", "install", "--isolated", "--no-cache-dir", "--no-deps",
         "--only-binary=:all:", "--require-hashes", "--progress-bar=off", "--disable-pip-version-check",
         "--index-url", INDEX, "--target", target, "-r", REQUIREMENTS],
        check=True, env={**os.environ, "TMPDIR": str(work)},
    )  # fmt: skip
    # For engines that run on Windows: 3 GB.
    for file in target.glob("tensorrt_libs/*_resource_win_*"):
        file.unlink()


def fetch() -> None:
    """Download what is missing. Several workers may start at once: one downloads and the others wait for it."""
    if built_in() or folder().is_dir():
        return
    store().mkdir(parents=True, exist_ok=True)
    with (store() / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if folder().is_dir():
            return
        # What an interrupted download, or an earlier version, left behind.
        for old in store().iterdir():
            if old.is_dir():
                shutil.rmtree(old)
        if shutil.disk_usage(store()).free < NEEDS_GB * 2**30:
            raise OSError(f"{store()} needs {NEEDS_GB} GB of free space")
        LOG.info("downloading TensorRT, NPP and nvidia-vfx from NVIDIA, under NVIDIA's terms")
        with tempfile.TemporaryDirectory(dir=store()) as work:
            made = Path(work) / "parts"
            _install(made, Path(work))
            made.rename(folder())
        LOG.info("NVIDIA's parts are ready")


def environment() -> dict[str, str]:
    """What a program needs to find them, or nothing."""
    parts = folder()
    if built_in() or not accepted() or not parts.is_dir():
        return {}
    # nvvfx does not find NPP and the CUDA runtime by itself.
    libraries = [
        parts / "nvidia/npp/lib",
        Path(sysconfig.get_path("purelib")) / "nvidia/cuda_runtime/lib",
    ]
    return {"PYTHONPATH": str(parts), "LD_LIBRARY_PATH": ":".join(map(str, libraries))}


def missing() -> dict[str, str]:
    """The models this installation cannot run, and what to do about each."""
    found = {}
    if not find_spec("nvvfx"):
        why = (
            "NVIDIA's part could not be downloaded: restart the worker to try again"
            if accepted()
            else f"needs a part of NVIDIA's: read docs/licences.md, then set {SETTING}=yes in .env"
        )
        found |= dict.fromkeys(VSR, why)
    if not os.access(SEEDVR, os.X_OK):
        why = "not in the image from Docker Hub: docs/licences.md says how to build one that has it"
        found |= dict.fromkeys(SEEDVR_ENGINES, why)
    return found


def prepare() -> None:
    """Never in the way of a start: without the parts the other models still run."""
    if built_in():
        return
    if not accepted():
        LOG.info(
            "%s is not yes: vsr and vsr-ultra are off, the other models run in PyTorch", SETTING
        )
        return
    try:
        fetch()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        LOG.error("could not get NVIDIA's parts, going on without them: %s", error)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "run", "missing"),
                        help="start: download if that is allowed and needed, then run the command. run: without "
                        "downloading. missing: list the models that cannot run")  # fmt: skip
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    if args.action == "missing":
        sys.stdout.writelines(f"{engine}\t{why}\n" for engine, why in missing().items())
        return
    if not args.command:
        parser.error("no command to run")
    if args.action == "start":
        prepare()
    os.environ.update(environment())
    os.execvp(args.command[0], args.command)


if __name__ == "__main__":
    main()
