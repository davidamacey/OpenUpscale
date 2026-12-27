#!/usr/bin/env python3
"""Upscale the picture of a video to its final size and encode it once, keeping every timestamp.

Picture only: openupscale.sh repairs motion before this and adds audio, subtitles and chapters afterwards, the
same way for every engine. Prints one line of JSON per file.
"""

from __future__ import annotations

import argparse
import gc
import json
import logging
import signal
import sys
import time
from collections import deque
from contextlib import closing, nullcontext
from dataclasses import dataclass, field, replace
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from decode import CardDecodeFailed
from encode import CODECS, QUALITY, Picture, VideoFile, encoders
from job import CannotRun, EngineOptions, Job, Source
from measure import Progress, Stopwatch
from on_cpu import OnCpu
from overlap import run_overlapped
from weights import OWN, SEEDVR_WEIGHTS

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

BEGAN = time.perf_counter()
LOG = logging.getLogger("openupscale.runner")
ENGINES = (
    "lanczos",
    "span",
    "x2plus",
    "anime",
    "general",
    "x4plus",
    "vsr",
    "vsr-ultra",
    *SEEDVR_WEIGHTS,
)
# Names under which video2x offered the same weights, still in saved jobs and rounds.
ALIASES = {"realesr-animevideov3": "anime", "realesrgan-plus": "x4plus"}
# Pictures that may wait before the model, and again before the encoder.
QUEUE_PICTURES = 8


class Route(Protocol):
    """What happens to a picture between decoding and encoding, one method per thread."""

    on_card: bool
    decode: str
    model: str
    job: Job

    @property
    def warm_up(self) -> int:
        """Pictures left out of the timings; known once the first is finished."""
        ...

    def pictures(self, watch: Stopwatch) -> Generator[tuple[Any, int, Source]]: ...
    def prepare(self, frame: Any, lap: Callable[[str], None]) -> Any: ...
    def upscale(self, pictures: Iterator[Any], lap: Callable[[str], None]) -> Iterator[Any]:
        """One for each, in their order. It may read ahead."""
        ...

    def finish(self, picture: Any, number: int, lap: Callable[[str], None]) -> Picture: ...
    def report(self) -> dict: ...


@dataclass(frozen=True)
class Item:
    picture: Any
    pts: int
    source: Source


@dataclass
class Watches:
    read: Stopwatch = field(default_factory=Stopwatch)
    model: Stopwatch = field(default_factory=Stopwatch)
    write: Stopwatch = field(default_factory=Stopwatch)


def read(route: Route, watch: Stopwatch) -> Generator[Item]:
    for frame, pts, source in route.pictures(watch):
        watch.start(1)
        yield Item(route.prepare(frame, watch.lap), pts, source)
        watch.lap("wait")


def write(route: Route, watch: Stopwatch, items: Iterator[Item]) -> VideoFile:
    progress = Progress(None, sys.stderr)
    output: VideoFile | None = None
    with closing(progress):
        try:
            for item in items:
                watch.lap("wait")
                watch.warm_up = route.warm_up
                watch.start(1)
                if output is None:
                    progress.total = item.source.total
                    output = VideoFile(route.job, item.source, encoders(route.job, route.on_card))
                output.write(route.finish(item.picture, watch.frames - 1, watch.lap), item.pts)
                watch.lap("encode")
                progress.update(watch.frames)
            if output is None:
                raise RuntimeError(f"no video frames in {route.job.source}")
            output.finish()
        finally:
            if output:
                output.close()
    watch.lap("encode")
    return output


def upscale(route: Route, sampler: Any = None) -> dict:
    """Write the finished picture of one file, and return the frame count and where the time went."""
    watches = Watches()
    startup_s = 0.0

    def model(items: Iterator[Item]) -> Iterator[Item]:
        nonlocal startup_s
        begun: deque[Item] = deque()

        def pictures() -> Iterator[Any]:
            for item in items:
                watches.model.lap("wait")
                watches.model.start(1)
                begun.append(item)
                yield item.picture

        for picture in route.upscale(pictures(), watches.model.lap):
            startup_s = startup_s or time.perf_counter() - BEGAN
            item = begun.popleft()
            yield Item(picture, item.pts, item.source)

    with sampler or nullcontext():
        output = run_overlapped(
            read(route, watches.read),
            model,
            lambda items: write(route, watches.write, items),
            QUEUE_PICTURES,
        )
    writing = watches.write
    return {
        "engine": route.job.engine,
        "input": route.job.source.name,
        "frames": writing.frames,
        "timed_frames": writing.timed_frames,
        "fps": round(writing.timed_frames / writing.wall, 2),
        "wall_seconds": round(writing.wall, 3),
        # From the start of Python until the first picture had been given to the model.
        "startup_s": round(startup_s, 2),
        "route": {
            "decode": route.decode,
            "model": route.model,
            "encode": output.used.name if output.used else None,
        },
        "codec": output.used.codec if output.used else None,
        "encode_fell_back": output.reasons,
        # Seconds per stage of each thread. The thread that waits least is the one to make faster.
        "read": watches.read.report(),
        "model": watches.model.report(),
        "write": writing.report(),
        **route.report(),
        "card": sampler.report() if sampler else {},
    }


def card_available() -> bool:
    if not find_spec("torch") or not find_spec("cvcuda"):
        return False
    import torch

    return torch.cuda.is_available()


def choose_route(job: Job, options: EngineOptions) -> Route:
    if card_available():
        if job.engine in SEEDVR_WEIGHTS:
            from seedvr import InWindows

            return InWindows(job, options)
        from on_card import OnCard

        return OnCard(job, options)
    if job.engine != "lanczos":
        raise RuntimeError(f"{job.engine} needs an NVIDIA card and the model runner image")
    LOG.warning("no NVIDIA card here: resizing on the CPU")
    return OnCpu(job)


def card_sampler(route: Route) -> Any:
    if not route.on_card:
        return None
    from on_card import card_uuid
    from sample import Sampler, card_reader

    return Sampler(card_reader(card_uuid()))


def stop(number: int, _frame: object) -> None:
    """End through the normal clean-up, once: a second signal must not interrupt it."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise SystemExit(128 + number)


def share_python() -> None:
    """The three threads mostly call into libraries, and wait for Python's lock after each call. Its usual
    turn of 5 ms halves the speed of the fast engines."""
    sys.setswitchinterval(0.0005)


def upscale_file(route: Route, job: Job) -> dict:
    route.job = job
    try:
        return upscale(route, card_sampler(route))
    except CardDecodeFailed as error:
        # From the beginning: a file must not be half one decoder's and half the other's.
        LOG.warning("%s: doing the file again with the CPU decoding", error)
        route.job = replace(job, cpu_decode=str(error))
        return upscale(route, card_sampler(route))


def run_all(jobs: list[Job], options: EngineOptions) -> int:
    """Every file with one engine, loaded once. A file that fails does not stop the others."""
    failed = 0
    route: Route | None = None
    for job in jobs:
        report = None
        try:
            if route is None:
                route = choose_route(job, options)
            report = upscale_file(route, job)
            sys.stdout.write(json.dumps(report) + "\n")
            sys.stdout.flush()
        except CannotRun as error:
            LOG.error("%s", error)
            failed += 1
        except (OSError, RuntimeError, TypeError, ValueError):
            LOG.exception("upscaling %s with %s failed", job.source, job.engine)
            failed += 1
        finally:
            if report is None:
                job.target.unlink(missing_ok=True)
    return 1 if failed else 0


def even(text: str) -> int:
    value = int(text)
    if value <= 0 or value % 2:
        raise argparse.ArgumentTypeError(f"{text} is not a positive even number")
    return value


def engine(text: str) -> str:
    if text not in (*ENGINES, *ALIASES) and not OWN.fullmatch(text):
        raise argparse.ArgumentTypeError(f"unknown engine: {text}")
    return text


def quality(text: str) -> str:
    if text not in QUALITY["hevc_nvenc"] and not text.isdecimal():
        raise argparse.ArgumentTypeError(f"{text} is not smaller, balanced, best or a number")
    return text


def read_jobs(args: argparse.Namespace) -> list[Job]:
    shared = {"engine": ALIASES.get(args.engine, args.engine), "quality": args.quality, "nvenc": args.encoder == "auto",
              "lossless": args.lossless, "grain": args.grain, "codec": args.codec, "bits": args.bits}  # fmt: skip
    if args.decode == "card":
        shared["cpu_decode"] = None
    if args.jobs is None:
        return [Job(args.input, args.output, width=args.width, height=args.height,
                    matrix=args.matrix, filters=args.filters, yields=args.yields, turn=args.turn,
                    **shared)]  # fmt: skip
    rows = [json.loads(line) for line in args.jobs.read_text().splitlines() if line.strip()]
    return [Job(Path(row["input"]), Path(row["output"]), width=even(str(row["width"])),
                height=even(str(row["height"])), matrix=row["matrix"], **shared)
            for row in rows]  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=engine, required=True,
                        help=f"{', '.join(ENGINES)}, or the id of an own model")  # fmt: skip
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--width", type=even, help="of the finished picture")
    parser.add_argument("--height", type=even, help="of the finished picture")
    parser.add_argument("--matrix", choices=("bt601", "bt709"), default="bt601",
                        help="colour matrix of the source")  # fmt: skip
    parser.add_argument("--filters", default="", help="motion repair: a chain of ffmpeg filters")
    parser.add_argument("--yields", type=Fraction, default=Fraction(1),
                        help="how many pictures the filters give for each one, such as 4/5")  # fmt: skip
    parser.add_argument("--turn", type=int, choices=(0, 90, 180, 270), default=0,
                        help="degrees to turn the picture against the clock")  # fmt: skip
    parser.add_argument("--decode", choices=("cpu", "card"), default="cpu",
                        help="card: where it gives the CPU's pictures; spares the CPU, but does not notice "
                        "damaged data")  # fmt: skip
    parser.add_argument("--jobs", type=Path, help="several files with the engine loaded once: a file of JSON "
                        "lines with input, output, width, height and matrix")  # fmt: skip
    parser.add_argument("--models", type=Path, default=Path("/models"))
    parser.add_argument(
        "--engines",
        type=Path,
        default=Path("/engines"),
        help="where built TensorRT engines are kept",
    )
    parser.add_argument("--runtime", choices=("auto", "torch"), default="auto")
    parser.add_argument(
        "--check",
        type=int,
        default=8,
        help="pictures to compare with the model in full precision; 0 for all",
    )
    parser.add_argument(
        "--quality",
        type=quality,
        default="balanced",
        help="smaller, balanced, best, or the encoder's own number, where lower is better",
    )
    parser.add_argument("--codec", choices=CODECS, default="hevc")
    parser.add_argument("--bits", type=int, choices=(8, 10), default=8)
    parser.add_argument("--encoder", choices=("auto", "x265"), default="auto", help="x265 keeps to the CPU, "
                        "for every codec")  # fmt: skip
    parser.add_argument(
        "--lossless", action="store_true", help="write FFV1, to compare pictures exactly"
    )
    parser.add_argument(
        "--grain", action="store_true", help="light film grain over the finished picture"
    )
    args = parser.parse_args()
    single = [args.input, args.output, args.width, args.height]
    if any(value is None for value in single) if args.jobs is None else any(single):
        parser.error("give either --jobs, or --input, --output, --width and --height")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    share_python()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    return run_all(
        read_jobs(args),
        EngineOptions(args.models, args.engines, tensorrt=args.runtime == "auto", check=args.check),
    )


if __name__ == "__main__":
    CODE = main()
    # Python otherwise looks through all of PyTorch's objects again before it ends: half a second.
    gc.freeze()
    sys.exit(CODE)
