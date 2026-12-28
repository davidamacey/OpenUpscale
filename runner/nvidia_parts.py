#!/usr/bin/env python3
"""NVIDIA's TensorRT, NPP and nvidia-vfx in the image from Docker Hub: off until their terms are accepted.

NVIDIA's terms bind whoever uses these parts, so they are in /opt/nvidia, where nothing finds them by itself, and a
program sees them only with NVIDIA_LICENSE_ACCEPTED=yes. In an image that was built on the machine they are in the venv.
Without them the other models run in PyTorch, and vsr and vsr-ultra do not run.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import sysconfig
from importlib.util import find_spec
from pathlib import Path

LOG = logging.getLogger("openupscale.nvidia")
SETTING = "NVIDIA_LICENSE_ACCEPTED"
PARTS = Path("/opt/nvidia")
VSR = ("vsr", "vsr-ultra")


def accepted() -> bool:
    return os.environ.get(SETTING) == "yes"


def environment() -> dict[str, str]:
    """What a program needs to find them, or nothing."""
    if not accepted() or not PARTS.is_dir():
        return {}
    # nvvfx does not find NPP and the CUDA runtime by itself.
    libraries = [
        PARTS / "nvidia/npp/lib",
        Path(sysconfig.get_path("purelib")) / "nvidia/cuda_runtime/lib",
    ]
    return {"PYTHONPATH": str(PARTS), "LD_LIBRARY_PATH": ":".join(map(str, libraries))}


def missing() -> dict[str, str]:
    """The models this installation cannot run, and what to do about each."""
    if find_spec("nvvfx"):
        return {}
    why = (
        "NVIDIA's part is not in this image: pull or build it again"
        if accepted()
        else f"needs a part of NVIDIA's: read docs/licences.md, then set {SETTING}=yes in .env"
    )
    return dict.fromkeys(VSR, why)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "missing"),
                        help="run: the command, with NVIDIA's parts when their terms are accepted. missing: list the "
                        "models that cannot run")  # fmt: skip
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    if args.action == "missing":
        sys.stdout.writelines(f"{engine}\t{why}\n" for engine, why in missing().items())
        return
    if not args.command:
        parser.error("no command to run")
    if PARTS.is_dir() and not accepted():
        LOG.info(
            "%s is not yes: vsr and vsr-ultra are off, the other models run in PyTorch", SETTING
        )
    os.environ.update(environment())
    os.execvp(args.command[0], args.command)


if __name__ == "__main__":
    main()
