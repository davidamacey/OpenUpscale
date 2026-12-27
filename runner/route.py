"""Whether the graphics card may decode a file, settled from its packets before anything is decoded."""

from __future__ import annotations

from typing import TYPE_CHECKING

import av

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from job import Job

# What the card decodes to the very same pictures as the CPU, and what it only comes close with: the older
# standards leave the rounding of the inverse transform open.
EXACT = ("h264", "hevc")
CLOSE = ("mpeg4", "mpeg2video", "mpeg1video")
FORMATS = ("yuv420p", "yuvj420p")

# MPEG-4 Part 2 begins every picture with this, and has its kind in the next two bits: I, P, B or S.
PICTURE_START = b"\x00\x00\x01\xb6"
GLOBAL_MOTION = 3
# In 4 of 22 whole episodes the card fell below 45 dB. In the 11 looked at by position that began 125 pictures after
# the last new start, and within the first 100 none was below 47.
LONGEST_GROUP = 100


def has_global_motion(data: bytes) -> bool:
    """The card shows these pictures (S-VOPs) wrongly, by 24 dB and worse, without any error. A packet may hold
    several pictures."""
    at = data.find(PICTURE_START)
    while 0 <= at < len(data) - len(PICTURE_START):
        if data[at + len(PICTURE_START)] >> 6 == GLOBAL_MOTION:
            return True
        at = data.find(PICTURE_START, at + len(PICTURE_START))
    return False


def drifts(packets: Iterable[tuple[bytes, bool]]) -> str | None:
    """Why the card would end up too far from the CPU. packets: the data, and whether a picture that needs no
    other begins there. Each picture is built on the one before, so the small differences add up until then."""
    since = 0
    for data, starts_over in packets:
        since = 0 if starts_over else since + 1
        if since > LONGEST_GROUP:
            return f"more than {LONGEST_GROUP} pictures in a row build on each other, and the card's rounding adds up"
        if has_global_motion(data):
            return "MPEG-4 with global motion, which the card decodes wrongly"
    return None


def why_cpu(path: Path) -> str | None:
    """Why the card must not decode this file, or None."""
    with av.open(str(path)) as reader:
        video = reader.streams.video[0]
        context = video.codec_context
        if context.codec.canonical_name not in EXACT + CLOSE:
            return f"no card decoder for {context.codec.canonical_name}"
        if context.pix_fmt not in FORMATS:
            return f"no card decoder for {context.pix_fmt}"
        if context.width % 2 or context.height % 2:
            return "an odd picture size"
        if context.codec.canonical_name in CLOSE:
            return drifts((bytes(packet), packet.is_keyframe) for packet in reader.demux(video))
    return None


def settled(job: Job) -> str | None:
    """Why the CPU decodes, as far as the job alone says."""
    if job.cpu_decode:
        return job.cpu_decode
    return "the motion repair works on the CPU" if job.filters else None
