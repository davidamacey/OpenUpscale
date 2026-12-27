"""Decoding on the graphics card (NVDEC, through FFmpeg), with the pictures left there."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import zip_longest
from typing import TYPE_CHECKING, Any

import av
import torch
from av.codec.hwaccel import HWAccel
from checks import PERFECT, psnr
from decode import CardDecodeFailed, decode
from encode import SHARED_CONTEXT
from measure import Stopwatch
from route import EXACT, settled, why_cpu

if TYPE_CHECKING:
    from collections.abc import Generator

    from job import Job, Source

# Every picture must be this close to the CPU's, in dB. H.264 and HEVC have to be the same.
MIN_PSNR = 45.0
# How far a file is compared before it starts: this many groups of pictures.
TRIAL_GROUPS = 2


@dataclass(frozen=True)
class CardFrame:
    """A decoded picture on the card: brightness, and colour at half the size in pairs."""

    y: Any
    uv: Any
    color_range: int
    key_frame: bool


def take(frame: av.VideoFrame) -> CardFrame:
    """Copy a picture out of the decoder, which has few buffers and uses them again."""
    y, uv = (torch.from_dlpack(plane.__dlpack__()) for plane in frame.planes)
    height, width = frame.height, frame.width
    # The decoder finishes its pictures on the default stream, so the copy waits there for them.
    stream = torch.cuda.default_stream()
    with torch.cuda.stream(stream):
        y = y.reshape(height, width).clone()
        uv = uv.reshape(height // 2, width // 2, 2).clone()
    # The buffer goes back as soon as this returns.
    stream.synchronize()
    return CardFrame(y, uv, int(frame.color_range), bool(frame.key_frame))


def hwaccel() -> HWAccel:
    return HWAccel(
        "cuda", device="0", allow_software_fallback=False, is_hw_owned=True, options=SHARED_CONTEXT
    )


def _apart(want: av.VideoFrame, got: CardFrame) -> float:
    """How alike two decoders' pictures are, in dB."""
    data = torch.from_numpy(want.reformat(format="nv12").to_ndarray()).to(got.y.device)
    mine = torch.cat((got.y, got.uv.flatten(1)))
    return psnr((data.float() - mine.float()).square().mean().item())


def _trial(job: Job) -> str | None:
    """Decode the start of the file both ways. Why the card's pictures will not do, or None."""
    with av.open(str(job.source)) as reader:
        exact = reader.streams.video[0].codec_context.codec.canonical_name in EXACT
    limit = PERFECT if exact else MIN_PSNR
    on_cpu = decode(job, Stopwatch())
    on_card = decode(job, Stopwatch(), hwaccel=hwaccel(), take=take)
    groups = 0
    try:
        for number, (want, got) in enumerate(zip_longest(on_cpu, on_card)):
            if want is None or got is None or want[1] != got[1]:
                return f"the card gives other pictures or times from picture {number} on"
            groups += bool(want[0].key_frame)
            if groups > TRIAL_GROUPS:
                break
            alike = _apart(want[0], got[0])
            if alike < limit:
                return f"picture {number} is {alike:.1f} dB from the CPU's"
    finally:
        on_cpu.close()
        on_card.close()
    return None


def why_not(job: Job) -> str | None:
    """Why the CPU must decode this file, or None when the card may."""
    reason = settled(job) or why_cpu(job.source)
    if reason:
        return reason
    try:
        return _trial(job)
    except (av.FFmpegError, RuntimeError, ValueError) as error:
        return f"the card cannot decode it: {error}"


def decode_on_card(job: Job, watch: Stopwatch) -> Generator[tuple[CardFrame, int, Source]]:
    try:
        yield from decode(job, watch, hwaccel=hwaccel(), take=take)
    except (av.FFmpegError, RuntimeError, ValueError) as error:
        raise CardDecodeFailed(f"the card stopped decoding: {error}") from error
