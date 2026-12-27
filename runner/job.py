"""What one run is asked to do, and what its source turned out to be."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fractions import Fraction
    from pathlib import Path


@dataclass(frozen=True)
class Job:
    source: Path
    target: Path
    engine: str
    # Size of the finished picture; both even.
    width: int
    height: int
    # Colour matrix of the source. The result is always BT.709.
    matrix: str = "bt601"
    # hevc, h264 or av1, and bits per value: 8 or 10.
    codec: str = "hevc"
    bits: int = 8
    # Constant quality of the encoder; smaller is better and larger.
    quality: int = 20
    # Try NVENC first; False encodes on the CPU.
    nvenc: bool = True
    # Write FFV1 with the pictures the encoder would get, to compare two runs exactly.
    lossless: bool = False


@dataclass(frozen=True)
class EngineOptions:
    # Folder of the weight files.
    models: Path
    # Folder for built TensorRT engines; writable.
    engines: Path
    # Try TensorRT before PyTorch.
    tensorrt: bool = True
    # Pictures to compare with the model in full precision; 0 compares every one.
    check: int = 8


@dataclass(frozen=True)
class Source:
    rate: Fraction
    time_base: Fraction
    # Frames in the whole file, as its header has it or as its length suggests; for progress only.
    total: int | None
