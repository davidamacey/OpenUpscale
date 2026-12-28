#!/usr/bin/env python3
"""Measure how near each model comes to a good picture that was made small and damaged first.

    scripts/quality.py CLIP [CLIP ...] --lines 1080 [--engines span,x2plus] [--gpu 0]

Each CLIP is a short, clean, progressive excerpt with at least --lines lines. It is shrunk to SD twice: once without
loss ("clean") and once as an old rip ("rip": MPEG-4 at the quantizer of --damage). Every engine then enlarges it to
the size it had, and the result is compared with the excerpt: PSNR and SSIM of the brightness, VMAF, and VMAF NEG,
which takes no credit for added sharpness. The grader of the web app measures the same files beside a plain resize.
What each number can and cannot say: docs/quality.md. Rows go to results/quality/ (ignored by git).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import statistics
import subprocess
import sys
from pathlib import Path

from bench import ENGINES, nvidia_smi
from media_matrix import Case, probe, upscale

ROOT = Path(__file__).resolve().parents[1]
PLAIN = "lanczos"
# Of SD: the width follows from the clip.
SMALL_LINES = {1080: 480, 720: 360, 480: 240}
# So little loss that the encoder does not blur the difference between two models.
NEAR_LOSSLESS = ("--quality", "10")
VMAF = {"vmaf": "vmaf_v0.6.1", "vmaf_neg": "vmaf_v0.6.1neg"}
GRADED = ("blockiness", "sharpness", "arniqa", "uvq", "halo", "source_match", "embedding_match", "flicker")  # fmt: skip


def needs_vmaf() -> None:
    """Said before the work begins: the ffmpeg of Debian and Ubuntu has no libvmaf."""
    done = subprocess.run(["ffmpeg", "-v", "error", "-filters"], capture_output=True, text=True, check=True)  # fmt: skip
    if " libvmaf " not in done.stdout:
        sys.exit(
            "error: this ffmpeg has no libvmaf. Put one that has it first on PATH (docs/reproduce.md)"
        )


def model_store() -> str:
    """The folder that the command line uses: MODEL_STORE_DIR of the environment or .env, else weights/."""
    script = f'ROOT={shlex.quote(str(ROOT))}; source scripts/env_file.sh; printf %s "$model_store"'
    done = subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True, check=True)  # fmt: skip
    return done.stdout


def needs_grader(image: str, store: Path) -> None:
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, check=False).returncode:  # fmt: skip
        sys.exit(
            f"error: the grader needs the web app's image {image}: ./setup-openupscale.sh --web, or --no-grader"
        )
    rows = (line.split("\t") for line in (ROOT / "models/manifest.tsv").read_text().splitlines())
    missing = [row[2] for row in rows if row[1:2] == ["grading"] and not (store / row[2]).is_file()]
    if missing:
        sys.exit(
            f"error: weights of the grader are missing in {store}: scripts/fetch_models.sh grading, or --no-grader"
        )


def ffmpeg(*arguments: object) -> str:
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-y", *map(str, arguments)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        sys.exit(f"error: {' '.join(command)}\n{done.stderr[-2000:]}")
    return done.stderr


def tagged(matrix: str, primaries: str) -> list[str]:
    return ["-colorspace", matrix, "-color_primaries", primaries, "-color_trc", matrix, "-color_range", "tv"]  # fmt: skip


def prepare(clip: Path, folder: Path, lines: int, damage: int) -> dict[str, Path]:
    """The excerpt at its full size, and the two small ones."""
    folder.mkdir(parents=True, exist_ok=True)
    video = probe(clip, "-show_streams", "-select_streams", "v:0")["streams"][0]
    small = SMALL_LINES[lines]
    if video["width"] * 9 >= video["height"] * 15:
        # Widescreen SD has fewer lines at the same width.
        small = small * 3 // 4
    wide, narrow = (2 * round(video["width"] * n / video["height"] / 2) for n in (lines, small))
    here = "bt709" if video["height"] > 576 else "bt601"
    files = {"reference": folder / "reference.mkv", "clean": folder / "clean.mkv", "rip": folder / "rip.avi"}  # fmt: skip
    ffmpeg("-i", clip, "-an", "-vf", f"scale={wide}:{lines}:flags=bicubic:in_color_matrix={here}:out_color_matrix=bt709"
           ",setsar=1,format=yuv420p", "-c:v", "ffv1", *tagged("bt709", "bt709"), files["reference"])  # fmt: skip
    shrink = f"scale={narrow}:{small}:flags=bicubic:in_color_matrix=bt709:out_color_matrix=bt601,setsar=1,format=yuv420p"  # fmt: skip
    sd = tagged("smpte170m", "smpte170m")
    ffmpeg("-i", files["reference"], "-vf", shrink, "-c:v", "ffv1", *sd, files["clean"])
    ffmpeg("-i", files["clean"], "-c:v", "mpeg4", "-q:v", damage, "-g", 250, *sd, files["rip"])
    return files


def fidelity(made: Path, reference: Path) -> dict[str, float]:
    """Means over the pictures, paired by number, of the brightness only."""
    models = "|".join(f"version={version}\\:name={name}" for name, version in VMAF.items())
    log = made.with_suffix(".vmaf.json")
    chain = (f"[0:v]setpts=N/25/TB,format=yuv420p,split[a][b];[1:v]setpts=N/25/TB,format=yuv420p,split[c][d];[a][c]ssim[s];"
             f"[b][d]libvmaf=model='{models}':feature=name=psnr:log_fmt=json:log_path={log}:n_threads=8")  # fmt: skip
    said = ffmpeg("-i", made, "-i", reference, "-lavfi", chain + ";[s]nullsink", "-f", "null", "-")
    scores = json.loads(log.read_text())
    log.unlink()
    pooled = scores["pooled_metrics"]
    found = {name: round(pooled[name]["mean"], 2) for name in VMAF}
    # Of a hundred pictures, one is worse.
    found["vmaf_low"] = sorted(f["metrics"]["vmaf"] for f in scores["frames"])[len(scores["frames"]) // 100]  # fmt: skip
    found["psnr"] = round(pooled["psnr_y"]["mean"], 2)
    found["ssim"] = round(float(re.search(r"SSIM Y:([0-9.]+)", said)[1]), 4)
    return found


def graded(clips: list[dict], folder: Path, args: argparse.Namespace) -> dict:
    """The grader's own report, from the worker image: it needs PyTorch and its weights."""
    (folder / "request.json").write_text(json.dumps({"clips": clips}))
    command = ["docker", "run", "--rm", "--gpus", f"device={args.gpu}", "--network", "none", "-w", "/app",
               "--user", f"{os.getuid()}:{os.getgid()}", "-v", f"{args.store}:/models:ro", "-v", f"{folder}:{folder}",
               args.image, "python", "-m", "grader.grade_clips", "--request", str(folder / "request.json"),
               "--report", str(folder / "report.json")]  # fmt: skip
    subprocess.run(command, check=True)
    return json.loads((folder / "report.json").read_text())["versions"]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("clips", type=Path, nargs="+")
    parser.add_argument("--lines", type=int, choices=list(SMALL_LINES), default=1080)
    parser.add_argument("--engines", default=",".join(ENGINES))
    parser.add_argument("--damage", type=int, default=6, help="quantizer of the rip, 2 to 31")
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--store", type=Path, default=model_store(), help="model store, for the grader")  # fmt: skip
    parser.add_argument("--image", default="openupscale-worker:local")
    parser.add_argument("--no-grader", action="store_true", help="only the comparison with the good picture")  # fmt: skip
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "quality")
    args = parser.parse_args()
    needs_vmaf()
    if not args.no_grader:
        needs_grader(args.image, args.store)
    engines = [PLAIN, *(name for name in args.engines.split(",") if name != PLAIN)]
    print(f"on {nvidia_smi(args.gpu, 'name')} (GPU {args.gpu})")
    rows, requests = [], []
    out = args.out.resolve()
    for clip in args.clips:
        files = prepare(clip, out / clip.stem, args.lines, args.damage)
        for source in ("clean", "rip"):
            made = {}
            for engine in engines:
                case = Case(engine, files[source], engine, args.lines, bits=10, options=(*NEAR_LOSSLESS, "--motion", "progressive"))  # fmt: skip
                made[engine], run = upscale(case, out / clip.stem / source / engine, args.gpu)
                if not run["ok"]:
                    sys.exit(f"error: {engine} on {clip.name}: {run['error']}")
                row = {"clip": clip.stem, "source": source, "engine": engine} | fidelity(made[engine], files["reference"])  # fmt: skip
                rows.append(row)
                print(row, flush=True)
            small = probe(files[source], "-show_streams")["streams"][0]
            requests.append({
                "baseline": str(made[PLAIN]), "coded_size": [small["width"], small["height"]],
                "versions": {f"{clip.stem}/{source}/{engine}": str(file) for engine, file in made.items()},
            })  # fmt: skip
    found = {} if args.no_grader else graded(requests, out, args)
    for row in rows:
        readings = found.get(f"{row['clip']}/{row['source']}/{row['engine']}", {})
        row |= {name: (readings.get(name) or {}).get("value") for name in GRADED}
        row["readings"] = readings
    (out / f"rows-{args.lines}.json").write_text(json.dumps(rows, indent=1))
    for source in ("clean", "rip"):
        print(f"\n{source}, means over {len(args.clips)} clips")
        columns = ("psnr", "ssim", *VMAF, *GRADED)
        print(f"{'':<12}" + "".join(f"{name:>16}" for name in columns))
        for engine in engines:
            own = [row for row in rows if (row["engine"], row["source"]) == (engine, source)]
            means = [[row[name] for row in own if row[name] is not None] for name in columns]
            print(f"{engine:<12}" + "".join(f"{statistics.fmean(m):>16.4f}" if m else f"{'-':>16}" for m in means))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
