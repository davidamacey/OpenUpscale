"""What one run is asked to do, and what its source turned out to be."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


class CannotRun(RuntimeError):
    """This machine or installation cannot run the model at all; the message says what it lacks."""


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
    # Motion repair: a chain of ffmpeg filters, and how many pictures it gives for each one it gets.
    filters: str = ""
    yields: Fraction = Fraction(1)
    # Degrees to turn the picture against the clock: 0, 90, 180 or 270. width and height are those after it.
    turn: int = 0
    # Why the CPU decodes; None lets the card do it where it can. The card says nothing about damaged data and shows
    # rubbish there, and it is no faster than the CPU, so it has to be asked for.
    cpu_decode: str | None = "the card was not asked to"
    # hevc, h264, av1 or av1-cpu, and bits per value: 8 or 10. A card without AV1 writes HEVC for av1.
    codec: str = "hevc"
    bits: int = 8
    # smaller, balanced, best, or the encoder's own number, where lower is better and larger.
    quality: str = "balanced"
    # Try NVENC first; False encodes on the CPU.
    nvenc: bool = True
    # Write FFV1 with the pictures the encoder would get, to compare two runs exactly.
    lossless: bool = False
    # Film grain over the finished picture: new in every one, and in the brightness only.
    grain: bool = False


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
