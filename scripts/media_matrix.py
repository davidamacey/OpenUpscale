#!/usr/bin/env python3
"""Run every model, codec and option on real videos through openupscale.sh, and check each finished file in full.

    scripts/media_matrix.py CLIP [--also CLIP ...] [--groups engines,codecs,options,sources] [--gpu 0] [--runs 1]

scripts/gpu_smoke.sh asks whether things run, on a generated clip. This asks whether the file is right: it is decoded
to the end, its pictures are counted against the source's, and size, shape, colour tags, start, length, tracks,
languages and chapters are compared. Every picture must also resemble a plain resize of the same moment, so that one
black, torn or misplaced picture is found. CLIP should be short (10 to 60 s) and have fewer than 720 lines; the clips
after --also are other kinds of source: interlaced, telecined, anamorphic, with several tracks.

Files, one PNG per case, and rows.json (with speeds) go to results/matrix/ (ignored by git: NVIDIA's licence keeps
timings of its VSR private). For speed side by side use bench.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from bench import ENGINES, nvidia_smi, runner_report

ROOT = Path(__file__).resolve().parents[1]
# Pictures that motion repair makes of each one, as motion_yield in scripts/motion.sh.
YIELD = {"progressive": Fraction(1), "match": Fraction(1), "ivtc": Fraction(4, 5), "bob": Fraction(2)}  # fmt: skip
# At the ends of a clip, repair may lack the neighbour it needs.
SPARE_PICTURES = {"progressive": 0, "match": 0, "ivtc": 2, "bob": 1}
LEAST_SIMILAR = 0.5
MOST_SECONDS_OFF = 0.1


@dataclass(frozen=True)
class Case:
    name: str
    clip: Path
    engine: str = "span"
    height: int = 1080
    codec: str = "hevc"
    bits: int = 8
    container: str = "mkv"
    options: tuple[str, ...] = ()

    @property
    def arguments(self) -> list[str]:
        return [
            "--model", self.engine, "--height", str(self.height), "--codec", self.codec, "--bits", str(self.bits),
            "--container", self.container, *self.options,
        ]  # fmt: skip


def codec_cases(clip: Path) -> list[Case]:
    cases = []
    for codec, depths in (("hevc", (8, 10)), ("h264", (8,)), ("av1", (8, 10)), ("av1-cpu", (8, 10))):  # fmt: skip
        cases += [
            Case(f"{codec}-{bits}bit-{quality}", clip, codec=codec, bits=bits, options=("--quality", quality))
            for bits in depths
            for quality in ("best", "balanced", "smaller")
        ]  # fmt: skip
        cases.append(Case(f"{codec}-mp4", clip, codec=codec, container="mp4"))
    return cases


def option_cases(clip: Path) -> list[Case]:
    filters = ("deblock", "denoise", "dehalo", "grain", "deblock,denoise,dehalo,grain")
    return [
        *(Case(f"clean-{name.replace(',', '-')}", clip, options=("--clean", name)) for name in filters),
        Case("grain-10bit-av1-cpu", clip, codec="av1-cpu", bits=10, options=("--clean", "grain")),
        Case("aspect-4x3", clip, options=("--aspect", "4:3")),
        Case("aspect-16x9", clip, options=("--aspect", "16:9")),
        Case("audio-aac-mp4", clip, container="mp4", options=("--audio", "aac")),
        Case("720p", clip, height=720),
        Case("2160p", clip, height=2160),
        Case("quality-number", clip, options=("--quality", "24")),
    ]  # fmt: skip


def source_cases(clips: list[Path]) -> list[Case]:
    return [Case(f"source-{clip.stem}-{name}", clip, engine=name) for clip in clips for name in ("lanczos", "span")]  # fmt: skip


def probe(file: Path, *what: str) -> dict:
    command = ["ffprobe", "-v", "error", *what, "-of", "json", str(file)]
    return json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)


def facts(file: Path) -> dict:
    """What there is to compare of a file."""
    found = probe(file, "-show_streams", "-show_format", "-show_chapters")
    video = next(s for s in found["streams"] if s["codec_type"] == "video")
    others = [s for s in found["streams"] if s["codec_type"] in ("audio", "subtitle")]
    packets = probe(
        file, "-select_streams", "v:0", "-show_entries", "packet=pts_time,dts_time,flags"
    )
    # Those marked D were trimmed away without encoding: no decoder shows them.
    times = [float(p.get("pts_time", p.get("dts_time", "nan"))) for p in packets["packets"] if "D" not in p["flags"]]  # fmt: skip
    # The decoder's time of the first picture, if it knows one: AVI has no showing times.
    shown = probe(file, "-select_streams", "v:0", "-read_intervals", "%+20", "-show_entries", "frame=best_effort_timestamp_time")  # fmt: skip
    first = float(shown["frames"][0].get("best_effort_timestamp_time", min(times)))
    starts = [float(s["start_time"]) for s in others if s["codec_type"] == "audio" and "start_time" in s]  # fmt: skip
    return {
        "video": video,
        "pictures": len(times),
        "seconds": max(times) - min(times),
        # The sound against the picture.
        "sound_after": starts[0] - first if starts else None,
        "tracks": [(s["codec_type"], s.get("tags", {}).get("language", "und")) for s in others],
        "chapters": len(found["chapters"]),
        "megabytes": round(file.stat().st_size / 1e6, 2),
    }


def decode_errors(file: Path) -> tuple[int, set[str]]:
    """Every picture and sound, through the decoder: how many pictures came out, and its complaints."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(file), "-map", "0:v", "-map", "0:a?",
               "-fps_mode", "passthrough", "-enc_time_base", "demux", "-progress", "-", "-f", "null", "-"]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    counted = re.findall(r"^frame=(\d+)", done.stdout, re.MULTILINE)
    # Without addresses and track numbers, which differ between a file and its source.
    complaints = {
        re.sub(r" @ 0x[0-9a-f]+|(?<=st)#\d+:\d+", "", line) for line in done.stderr.splitlines()
    }
    return int(counted[-1]) if counted else 0, complaints


def similarity(file: Path, plain: Path) -> tuple[float, float]:
    """SSIM of every picture against the plain resize: the mean and the worst. Pictures are paired by number."""
    chain = "[0:v]format=yuv420p,setpts=N/25/TB[a];[1:v]format=yuv420p,setpts=N/25/TB[b];[a][b]ssim=stats_file=-"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(file), "-i", str(plain), "-lavfi", chain,
               "-f", "null", "-"]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    values = [float(v) for v in re.findall(r"All:([0-9.]+)", done.stdout)]
    return round(statistics.fmean(values), 4), round(min(values), 4)


def upscale(case: Case, folder: Path, gpu: int, **settings: str) -> tuple[Path, dict]:
    folder.mkdir(parents=True, exist_ok=True)
    made = folder / f"{case.clip.stem}.{case.height}p.{case.container}"
    made.unlink(missing_ok=True)
    command = [str(ROOT / "openupscale.sh"), "upscale", str(case.clip), "-o", str(folder), "--gpu", str(gpu),
               *case.arguments]  # fmt: skip
    load, began = os.getloadavg()[0], time.monotonic()
    done = subprocess.run(
        command, capture_output=True, text=True, check=False, env={**os.environ, **settings}
    )
    seconds = time.monotonic() - began
    (folder / "log.txt").write_text(done.stdout + done.stderr)
    report = runner_report(done.stdout)
    motion = re.search(r"^motion: (\w+)", done.stdout, re.MULTILINE)
    return made, {
        "ok": done.returncode == 0 and made.is_file(),
        "error": None if done.returncode == 0 else (done.stdout + done.stderr)[-500:],
        "seconds": round(seconds, 2),
        "fps": report.get("fps"),
        "load": round(max(load, os.getloadavg()[0]), 1),
        "motion": motion[1] if motion else "progressive",
        "report": report,
    }


def expected_width(source: dict, case: Case) -> int:
    ratio = Fraction(source["width"], source["height"])
    pixel = source.get("sample_aspect_ratio", "1:1")
    if re.fullmatch(r"[1-9]\d*:[1-9]\d*", pixel):
        ratio *= Fraction(*map(int, pixel.split(":")))
    # As target_width in openupscale.sh: a line from 16:9 or 4:3 is that shape.
    lines = {shape: abs(ratio * source["height"] / shape - source["height"]) for shape in (Fraction(16, 9), Fraction(4, 3))}  # fmt: skip
    ratio = next((shape for shape, off in lines.items() if off <= 1), ratio)
    if "--aspect" in case.options:
        ratio = Fraction(*map(int, case.options[case.options.index("--aspect") + 1].split(":")))
    return int(ratio * case.height / 2 + Fraction(1, 2)) * 2


def faults(case: Case, made: Path, motion: str) -> tuple[list[str], dict]:
    """What is wrong with a finished file, and the facts about it."""
    source, result = facts(case.clip), facts(made)
    video = result["video"]
    decoded, complaint = decode_errors(made)
    there, known = decode_errors(case.clip)
    # The sound is copied with its damage: a clip cut from a longer file often begins inside a packet of it.
    complaint = "\n".join(sorted(complaint - known))
    codecs = {"av1": ("av1", "hevc")}.get(case.codec, (case.codec.removesuffix("-cpu"),))
    # Where a packet of a film holds no picture, the one before is repeated, so that the film keeps its time.
    pictures = round((source["pictures"] if motion == "ivtc" else there) * YIELD[motion])
    sound = (source["sound_after"], result["sound_after"])
    size, wanted = (video["width"], video["height"]), (expected_width(source["video"], case), case.height)  # fmt: skip
    pixels = "yuv420p" if case.bits == 8 else "yuv420p10le"
    colours = (video.get("color_space"), video.get("color_range"))
    checks = (
        ("decoder", complaint, "silent", not complaint),
        ("codec", video["codec_name"], codecs, video["codec_name"] in codecs),
        ("pixels", video["pix_fmt"], pixels, video["pix_fmt"] == pixels),
        ("size", size, wanted, size == wanted),
        ("pixel shape", video.get("sample_aspect_ratio"), "1:1", video.get("sample_aspect_ratio") == "1:1"),
        ("pictures", result["pictures"], pictures, abs(result["pictures"] - pictures) <= SPARE_PICTURES[motion]),
        ("decoded pictures", decoded, result["pictures"], decoded == result["pictures"]),
        ("seconds", result["seconds"], source["seconds"],
         abs(result["seconds"] - source["seconds"]) <= MOST_SECONDS_OFF),
        ("sound after picture", sound[1], sound[0], None in sound or abs(sound[1] - sound[0]) <= MOST_SECONDS_OFF / 2),
        ("colours", colours, "bt709, tv", colours == ("bt709", "tv")),
        ("tracks", result["tracks"], source["tracks"], result["tracks"] == source["tracks"]),
        ("chapters", result["chapters"], source["chapters"], result["chapters"] == source["chapters"]),
    )  # fmt: skip
    wrong = [f"{what}: {got}, not {want}" for what, got, want, fine in checks if not fine]
    kept = ("pictures", "seconds", "sound_after", "tracks", "chapters", "megabytes")
    names = ("codec_name", "pix_fmt", "width", "height", "color_primaries", "color_transfer", "bit_rate")  # fmt: skip
    return wrong, {name: result[name] for name in kept} | {name: video.get(name) for name in names}


def run_case(case: Case, args: argparse.Namespace) -> dict:
    folder = args.out / case.name
    runs = []
    for _ in range(args.runs):
        made, run = upscale(case, folder, args.gpu)
        runs.append(run)
    row = {"case": case.name, "clip": case.clip.name, "arguments": case.arguments, "runs": runs}
    if not run["ok"]:
        return row | {"wrong": [f"did not run: {run['error']}"]}
    wrong, about = faults(case, made, run["motion"])
    plain_folder = args.out / f"plain-{case.clip.stem}-{case.height}-{about['width']}"
    plain = plain_folder / f"{case.clip.stem}.{case.height}p.mkv"
    if not plain.is_file():
        shape = [o for o in case.options if o in ("--aspect", "4:3", "16:9")]
        resize = Case("plain", case.clip, "lanczos", case.height, options=("--quality", "best", *shape))  # fmt: skip
        upscale(resize, plain_folder, args.gpu)
    mean, worst = similarity(made, plain)
    if worst < LEAST_SIMILAR:
        wrong.append(f"a picture is unlike the plain resize: SSIM {worst}")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(about["seconds"] / 2), "-i", str(made),
               "-frames:v", "1", str(args.out / f"{case.name}.png")]  # fmt: skip
    subprocess.run(command, check=True)
    if not args.keep:
        made.unlink()
    return row | about | {"ssim_mean": mean, "ssim_worst": worst, "wrong": wrong}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("clip", type=Path)
    parser.add_argument("--also", type=Path, nargs="+", default=[], help="other kinds of source")
    parser.add_argument("--groups", default="engines,codecs,options,sources")
    parser.add_argument("--engines", default=",".join(ENGINES))
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--runs", type=int, default=1, help="of each case, for its speed")
    parser.add_argument("--keep", action="store_true", help="keep the finished videos")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "matrix")
    args = parser.parse_args()
    clip = args.clip.resolve()
    groups = {
        "engines": [Case(f"engine-{name}", clip, engine=name) for name in args.engines.split(",")],
        "codecs": codec_cases(clip),
        "options": option_cases(clip),
        "sources": source_cases([file.resolve() for file in args.also]),
    }
    rows = []
    print(f"on {nvidia_smi(args.gpu, 'name')} (GPU {args.gpu})")
    for case in (case for name in args.groups.split(",") for case in groups[name]):
        row = run_case(case, args)
        rows.append(row)
        speeds = [run["fps"] for run in row["runs"] if run["fps"]]
        print(
            f"{'FAIL' if row['wrong'] else 'ok  '} {case.name:<34} {row.get('codec_name')} {row.get('pix_fmt')} "
            f"{row.get('width')}x{row.get('height')} {row.get('pictures')} pictures {row['runs'][-1]['motion']} "
            f"{row.get('megabytes')} MB  loop {statistics.median(speeds) if speeds else '-'} fps, "
            f"whole {statistics.median(run['seconds'] for run in row['runs'])} s, load {row['runs'][-1]['load']}, "
            f"like plain {row.get('ssim_mean')} worst {row.get('ssim_worst')}"
            + "".join(f"\n     {fault}" for fault in row["wrong"]),
            flush=True,
        )
        (args.out / f"rows-{args.groups.replace(',', '-')}.json").write_text(json.dumps(rows, indent=1))  # fmt: skip
    return 1 if any(row["wrong"] for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
