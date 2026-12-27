"""The plain resize without a graphics card. The models have no such route: they would take days."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from av.video.reformatter import Interpolation, VideoReformatter

if TYPE_CHECKING:
    from collections.abc import Callable

    import av
    from job import Job

MATRICES = {"bt601": "itu601", "bt709": "itu709"}


@dataclass(frozen=True)
class CpuPicture:
    picture: av.VideoFrame

    def frame(self, on_card: bool) -> av.VideoFrame:
        if on_card:
            raise ValueError("the picture is not on the card")
        return self.picture


class OnCpu:
    on_card = False
    decode = "cpu"
    model = "swscale-lanczos"

    def __init__(self, job: Job) -> None:
        self.job = job
        # One converter for the whole run: frame.reformat() sets up a new one, with threads, per frame.
        self._convert = VideoReformatter()

    def prepare(
        self, frame: av.VideoFrame, lap: Callable[[str], None]
    ) -> av.VideoFrame:  # the route on the card books time here
        return frame

    def upscale(self, picture: av.VideoFrame, lap: Callable[[str], None]) -> av.VideoFrame:
        lap("model")
        return picture

    def finish(
        self,
        picture: av.VideoFrame,
        number: int,
        lap: Callable[[str], None],  # the route on the card checks the picture
    ) -> CpuPicture:
        made = self._convert.reformat(
            picture,
            width=self.job.width,
            height=self.job.height,
            format="yuv420p" if self.job.bits == 8 else "yuv420p10le",
            src_colorspace=MATRICES[self.job.matrix],
            dst_colorspace=MATRICES["bt709"],
            interpolation=Interpolation.LANCZOS,
        )
        lap("resize")
        return CpuPicture(made)

    def report(self) -> dict:
        return {}
