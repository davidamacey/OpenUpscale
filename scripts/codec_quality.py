#!/usr/bin/env python3
"""Size, speed and loss of every codec and quality word on real clips, each made whole through openupscale.sh.

    scripts/codec_quality.py CLIP [CLIP ...] [--engine span] [--gpu 0]

The loss is measured against the same model's pictures, kept with next to none (10-bit HEVC at number 1): VMAF, its
worst hundredth, PSNR and SSIM. So the scores say what the encoder lost, not whether the model did well. Rows go to
results/codecs/ (ignored by git). The choice of the numbers behind the words: docs/encoding.md.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from media_matrix import Case, facts, upscale
from quality import fidelity, needs_vmaf

ROOT = Path(__file__).resolve().parents[1]
WORDS = ("best", "balanced", "smaller")
# --codec, --bits, OPENUPSCALE_ENCODER: "x265" keeps the card out of it.
WAYS = (
    ("hevc", 8, "auto"),
    ("hevc", 10, "auto"),
    ("h264", 8, "auto"),
    ("av1-cpu", 8, "auto"),
    ("av1-cpu", 10, "auto"),
    ("hevc", 8, "x265"),
    ("h264", 8, "x265"),
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("clips", type=Path, nargs="+")
    parser.add_argument("--engine", default="span")
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "codecs")
    args = parser.parse_args()
    needs_vmaf()
    rows = []
    for clip in (file.resolve() for file in args.clips):
        folder = args.out.resolve() / clip.stem
        whole = Case("whole", clip, args.engine, bits=10, options=("--quality", "1"))
        reference, run = upscale(whole, folder / "whole", args.gpu)
        if not run["ok"]:
            sys.exit(f"error: {clip.name}: {run['error']}")
        for codec, bits, encoder in WAYS:
            for word in WORDS:
                case = Case(word, clip, args.engine, codec=codec, bits=bits, options=("--quality", word))  # fmt: skip
                made, run = upscale(case, folder / "made", args.gpu, OPENUPSCALE_ENCODER=encoder)
                if not run["ok"]:
                    sys.exit(f"error: {codec} on {clip.name}: {run['error']}")
                about = facts(made)
                row = {"clip": clip.stem, "codec": codec, "bits": bits, "encoder": run["report"].get("codec"), "word": word,
                       "megabytes_an_hour": round(about["megabytes"] / about["seconds"] * 3600), "fps": run["fps"],
                       "load": run["load"]} | fidelity(made, reference)  # fmt: skip
                rows.append(row)
                print(row, flush=True)
                made.unlink()
        reference.unlink()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "rows.json").write_text(json.dumps(rows, indent=1))
    columns = ("megabytes_an_hour", "vmaf", "vmaf_low", "psnr", "ssim", "fps")
    print(f"\nmeans over {len(args.clips)} clips\n{'':<26}" + "".join(f"{name:>19}" for name in columns))  # fmt: skip
    for key in dict.fromkeys((row["encoder"], row["bits"], row["word"]) for row in rows):
        own = [row for row in rows if (row["encoder"], row["bits"], row["word"]) == key]
        means = "".join(f"{statistics.fmean(row[name] for row in own):>19.3f}" for name in columns)
        print(f"{key[0]:<12}{key[1]:>3} {key[2]:<10}{means}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
