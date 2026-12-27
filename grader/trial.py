"""Check every measurement on real clips, and suggest scales and limits for a new rules file.

python -m grader.trial --models /models --out /work/grader-trial clip1.mkv clip2.mkv clip3.mkv

Each clip is a short SD excerpt. Harmless and harmful copies of it are made with ffmpeg and graded against
a plain resize. The table says for each clip whether each measurement tells them apart the right way.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from statistics import pstdev

import av

from grader.grade_clips import Grader, gpu_peak_mb, make_metrics

FFMPEG_TIMEOUT_S = 1800
MARGIN = 1.25
HARMLESS = {
    "reencoded": "null",
    "slightly-blurred": "gblur=sigma=0.4",
    "slightly-sharpened": "unsharp=5:5:0.3",
}
HARMFUL = {
    "blurred": "gblur=sigma=3",
    "sharpened": "unsharp=7:7:3",
    "flickering": "eq=brightness='0.06*mod(n,2)':eval=frame",
    # The middle of the picture mirrored: letters, faces and content are wrong, sharpness is not.
    "swapped": "split[a][b];[b]crop=iw/2:ih/2,hflip[c];[a][c]overlay=W/4:H/4",
}
BLOCKY = "blocky"
DEBLOCKED = "deblocked"
# Metric: (copy, copy, sign): the first copy's delta must be larger (1) or smaller (-1).
EXPECTED = [
    ("blockiness", BLOCKY, "reencoded", 1),
    ("blockiness", BLOCKY, DEBLOCKED, 1),
    ("sharpness", "blurred", "reencoded", 1),
    ("sharpness", "sharpened", "reencoded", -1),
    ("arniqa", "blurred", "reencoded", -1),
    ("arniqa", BLOCKY, "reencoded", -1),
    ("uvq", "blurred", "reencoded", -1),
    ("uvq", BLOCKY, "reencoded", -1),
    ("halo", "sharpened", "slightly-sharpened", 1),
    ("source_match", "swapped", "reencoded", -1),
    ("embedding_match", "swapped", "slightly-blurred", -1),
    ("lettering", "swapped", "slightly-blurred", 1),
    ("faces", "swapped", "slightly-blurred", -1),
    ("flicker", "flickering", "reencoded", 1),
]


def ffmpeg(*arguments: str) -> None:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", *arguments],
        check=True,
        timeout=FFMPEG_TIMEOUT_S,
    )


def make_copies(source: Path, folder: Path, height: int, seconds: int) -> dict:
    """A grading request for the source: a plain resize and the control copies of it."""
    folder.mkdir(parents=True, exist_ok=True)
    encode = ["-an", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p"]
    resize = f"scale=-2:{height}:flags=lanczos"
    blocks = folder / "blocks.avi"
    ffmpeg("-i", str(source), "-t", str(seconds), "-an", "-c:v", "mpeg4", "-q:v", "12", str(blocks))
    baseline = folder / "baseline.mp4"
    ffmpeg("-i", str(source), "-t", str(seconds), "-vf", resize, *encode, str(baseline))
    versions = {BLOCKY: (blocks, resize), DEBLOCKED: (blocks, f"deblock=strong:8,{resize}")}
    versions |= {name: (baseline, chain) for name, chain in (HARMLESS | HARMFUL).items()}
    for name, (start, chain) in versions.items():
        ffmpeg("-i", str(start), "-vf", chain, *encode, str(folder / f"{name}.mp4"))
    with av.open(str(source)) as reader:
        picture = reader.streams.video[0].codec_context
        size = [picture.width, picture.height]
    return {
        "baseline": str(baseline),
        "coded_size": size,
        "versions": {name: str(folder / f"{name}.mp4") for name in versions},
    }


def delta(readings: dict, metric: str) -> float | None:
    return (readings.get(metric) or {}).get("delta")


def verdicts(found: dict[str, dict]) -> list[str]:
    lines = []
    for metric, first, second, sign in EXPECTED:
        a, b = delta(found[first], metric), delta(found[second], metric)
        if a is None or b is None:
            verdict = "n/a "
        else:
            verdict = "ok  " if (a - b) * sign > 0 else "MISS"
        lines.append(f"{verdict} {metric}: {first} {a} against {second} {b}")
    return lines


def suggestions(clips: list[dict[str, dict]]) -> dict[str, dict[str, float]]:
    """Scale: spread over all copies. Limit: the worst harmless value on either side plus a margin."""
    found = {}
    for metric in sorted({name for clip in clips for copy in clip.values() for name in copy}):
        every = [d for clip in clips for c in clip.values() if (d := delta(c, metric)) is not None]
        fine = [
            d for clip in clips for name in HARMLESS if (d := delta(clip[name], metric)) is not None
        ]
        if every and fine:
            found[metric] = {
                "scale": pstdev(every),
                "limit_if_lower_is_better": max(0.0, *fine) * MARGIN,
                "limit_if_higher_is_better": min(0.0, *fine) * MARGIN,
            }
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True, help="folder for the copies and report")
    parser.add_argument("--models", type=Path, default=Path("/models"))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--faces", action="store_true")
    args = parser.parse_args()
    grader = Grader(make_metrics(args.models, args.device, faces=args.faces))
    clips = []
    for number, source in enumerate(args.sources, start=1):
        request = make_copies(source, args.out / str(number), args.height, args.seconds)
        clips.append(grader.grade(request))
        sys.stdout.write("\n".join([f"clip {number}", *verdicts(clips[-1]), ""]) + "\n")
    report = {
        "clips": clips,
        "suggested": suggestions(clips),
        "seconds": dict(grader.seconds),
        "gpu_mb": gpu_peak_mb(),
    }
    (args.out / "trial.json").write_text(json.dumps(report, indent=2))
    sys.stdout.write(json.dumps({k: v for k, v in report.items() if k != "clips"}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
