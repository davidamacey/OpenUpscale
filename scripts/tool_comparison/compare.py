#!/usr/bin/env python3
"""OpenUpscale against video2x and trtvideo: the same clip, card, weights and output size.

    scripts/tool_comparison/compare.py CLIP --models MODEL_STORE [--gpu 0] [--out results/compare]

CLIP is a progressive SD clip (only read). Every tool gets the same lossless H.264 copy of its pictures, runs in a
container without network, and is timed from `docker run` to its end, turn and turn about. Pictures are compared with
the same model in full precision (PyTorch FP32) in the runner image. Method and findings: docs/comparison.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RUNNER = "openupscale-runner:local"
VIDEO2X = "ghcr.io/k4yt3x/video2x:6.4.0"
TRTVIDEO = "ghcr.io/egor-fedorov/trtvideo:v0.7.0"
TRT_TOOLS = "ghcr.io/egor-fedorov/trtvideo-model-tools:v0.7.0"
# Our engine name: the model's own scale, its weight file, and video2x's name for the same weights.
MODELS = {
    "span": (2, "2xLiveActionV1_SPAN_490000", None),
    "x2plus": (2, "RealESRGAN_x2plus", None),
    "anime": (4, "realesr-animevideov3", "realesr-animevideov3"),
    "general": (4, "realesr-general-x4v3", None),
    "x4plus": (4, "RealESRGAN_x4plus", "realesrgan-plus"),
}
# The heavy models, and every 4x one (2560x1920 to compare), are given the start of the clip only.
SHORT = {"span": 300, "anime": 200, "general": 200, "x2plus": 200, "x4plus": 60}
QUALITY = 20
PRODUCT_HEIGHT = 1080
TIMEOUT = 1800
MATRICES = {"bt709": "bt709", "smpte170m": "bt601", "bt470bg": "bt601"}


def output(command: list[str]) -> str:
    done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    if done.returncode:
        raise RuntimeError(f"{' '.join(command[:12])} ...: {(done.stdout + done.stderr)[-1500:]}")
    return done.stdout + done.stderr


class Bench:
    def __init__(self, args: argparse.Namespace) -> None:
        self.gpu = args.gpu
        self.models = args.models.resolve()
        self.work = args.out.resolve() / "work"
        self.crops = args.out.resolve() / "crops"
        for folder in (self.work / "onnx", self.work / "engines", self.work / "ours", self.crops):
            folder.mkdir(parents=True, exist_ok=True)

    def docker(self, image: str, *arguments: str, entrypoint: str | None = None) -> str:
        """One container on one card, without network; the work folder is /work."""
        name = f"openupscale-compare-{os.getpid()}"
        command = [
            "docker", "run", "--rm", "--name", name, "--network", "none",
            "--gpus", f"device={self.gpu}", "-e", "NVIDIA_DRIVER_CAPABILITIES=all",
            "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
            "-v", f"{self.work}:/work", "-v", f"{self.models}:/models:ro",
            "-v", f"{HERE}:/tools:ro", "-v", f"{ROOT / 'runner'}:/runner:ro", "--workdir", "/work",
        ]  # fmt: skip
        if entrypoint:
            command += ["--entrypoint", entrypoint]
        try:
            return output([*command, image, *arguments])
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
            raise


def clip_name(model: str) -> str:
    return f"input-{SHORT[model]}.mp4" if model in SHORT else "input.mp4"


def size_of(clip: Path) -> tuple[int, int]:
    found = probe(clip)
    return found["width"], found["height"]


def probe(video: Path) -> dict:
    text = output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                   "-show_entries", "stream=width,height,color_space,nb_read_packets:format=duration,size",
                   "-of", "json", str(video)])  # fmt: skip
    data = json.loads(text)
    stream, form = data["streams"][0], data["format"]
    return {
        "width": stream["width"],
        "height": stream["height"],
        "matrix": MATRICES.get(stream.get("color_space", ""), "bt601"),
        "frames": int(stream["nb_read_packets"]),
        "mbps": int(form["size"]) * 8 / float(form["duration"]) / 1e6,
    }


def prepare_clips(bench: Bench, clip: Path) -> None:
    """The same pictures for every tool, in a form that all three can read. Not quite lossless (-qp 1): x264's
    lossless mode is a profile that NVDEC, which trtvideo decodes with, turns into broken blocks."""
    full = bench.work / "input.mp4"
    output(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(clip), "-map", "0:v:0", "-an",
            "-c:v", "libx264", "-qp", "1", "-pix_fmt", "yuv420p", "-color_range", "tv",
            "-colorspace", "smpte170m", "-color_primaries", "smpte170m", "-color_trc", "smpte170m",
            str(full)])  # fmt: skip
    for frames in set(SHORT.values()):
        output(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(full), "-frames:v", str(frames),
                "-c", "copy", str(bench.work / f"input-{frames}.mp4")])  # fmt: skip


def build_engines(bench: Bench, model: str) -> None:
    """trtvideo's engines, as its README makes them (FP16), and without the FP16 step (FP32)."""
    width, height = size_of(bench.work / "input.mp4")
    size = f"{width}x{height}"
    scale, weights, _ = MODELS[model]
    onnx = bench.work / "onnx" / f"{model}_{size}.onnx"
    if not onnx.exists():
        bench.docker(TRT_TOOLS, "export-onnx", "--model_path", f"/models/{weights}.pth",
                     "--output_dir", "/work/onnx", "--name", model, "--size", size)  # fmt: skip
    for precision in ("fp16", "fp32"):
        engine = bench.work / "engines" / f"{model}-{precision}.engine"
        if engine.exists():
            continue
        source = f"/work/onnx/{onnx.name}"
        if precision == "fp16":
            bench.docker(TRT_TOOLS, "prepare-onnx", source, "--precision", "fp16", "--scale", str(scale),
                         "--size", size, "--output_dir", "/work/onnx/fp16")  # fmt: skip
            made = next((bench.work / "onnx" / "fp16").glob(f"{model}_*.onnx"))
            source = f"/work/onnx/fp16/{made.name}"
        bench.docker(TRT_TOOLS, "build-engine", source, "-o", f"/work/engines/{engine.name}")


def ours_arguments(model: str, target: str, width: int, height: int, *extra: str) -> list[str]:
    return ["--engine", model, "--input", f"/work/{clip_name(model)}", "--output", f"/work/{target}",
            "--width", str(width), "--height", str(height), "--matrix", "bt601",
            "--models", "/models", "--engines", "/work/ours", "--quality", str(QUALITY), *extra]  # fmt: skip


def video2x_arguments(model: str, target: str, *, lossless: bool = False) -> list[str]:
    scale, _, name = MODELS[model]
    encoder = ["-c", "ffv1"] if lossless else [
        "-c", "hevc_nvenc", "-e", "preset=p6", "-e", "rc=vbr", "-e", f"cq={QUALITY}"]  # fmt: skip
    return ["-i", clip_name(model), "-o", target, "-p", "realesrgan", "-s", str(scale),
            "--realesrgan-model", str(name), "--pix-fmt", "yuv420p", "--no-progress", *encoder]  # fmt: skip


def report_line(text: str) -> dict:
    """The runner's one JSON line."""
    return next(json.loads(line) for line in text.splitlines() if line.startswith('{"engine"'))


def run_tool(bench: Bench, tool: str, model: str, target: str, mbps: float | None = None) -> str:
    """One whole run at the model's own scale."""
    scale = MODELS[model][0]
    width, height = (scale * side for side in size_of(bench.work / clip_name(model)))
    if tool == "ours":
        return bench.docker(RUNNER, *ours_arguments(model, target, width, height))
    if tool == "video2x":
        return bench.docker(
            VIDEO2X, *video2x_arguments(model, target), entrypoint="/usr/bin/video2x"
        )
    precision = tool.removeprefix("trtvideo-")
    return bench.docker(TRTVIDEO, "--engine", f"/work/engines/{model}-{precision}.engine", "--input",
                        clip_name(model), "--output", target, "--codec", "hevc", "--bitrate-mbps",
                        f"{mbps:.2f}", entrypoint="trtvideo")  # fmt: skip


def tools_for(model: str) -> list[str]:
    tools = ["ours", "trtvideo-fp16"]
    if MODELS[model][2]:
        tools.append("video2x")
    return tools


def card_state(gpu: int) -> dict:
    text = output(["nvidia-smi", f"--id={gpu}", "--query-gpu=utilization.gpu,memory.used",
                   "--format=csv,noheader,nounits"])  # fmt: skip
    busy, memory = (int(value) for value in text.split(","))
    return {"gpu_busy_before": busy, "card_mb_before": memory, "load": round(os.getloadavg()[0], 1)}


def wait_for_card(gpu: int, seconds: float = 600) -> dict:
    """A card that others compute on gives no time worth having; what was found is kept with the run."""
    deadline = time.monotonic() + seconds
    while (state := card_state(gpu))["gpu_busy_before"] > 5 and time.monotonic() < deadline:
        time.sleep(5)
    return state


def timed(bench: Bench, tool: str, model: str, mbps: float | None) -> dict:
    target = f"{model}-{tool}.mkv"
    (bench.work / target).unlink(missing_ok=True)
    state = wait_for_card(bench.gpu)
    began = time.monotonic()
    try:
        text = run_tool(bench, tool, model, target, mbps)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        return {**state, "error": str(error)[-800:]}
    row = {**state, "seconds": round(time.monotonic() - began, 2), **probe(bench.work / target)}
    row["fps"] = round(row["frames"] / row["seconds"], 2)
    if tool == "ours":
        report = report_line(text)
        row |= {
            "loop_fps": report["fps"],
            "start_s": report["startup_s"],
            "route": report["route"]["model"],
        }
    return row


def speed(bench: Bench, model: str, runs: int) -> dict:
    rows: dict[str, list[dict]] = {tool: [] for tool in tools_for(model)}
    # Builds our own engine, so that no timed run pays for it. Ours goes first in every round, and trtvideo,
    # which only takes a bitrate, is given the one that ours came to.
    run_tool(bench, "ours", model, f"{model}-warm.mkv")
    for _ in range(runs):
        for tool, made in rows.items():
            mbps = next((r["mbps"] for r in rows["ours"] if "mbps" in r), None)
            made.append(timed(bench, tool, model, mbps))
            print(model, tool, json.dumps(made[-1]), flush=True)
    return rows


def to_product_size(bench: Bench, model: str, tool: str) -> dict:
    """What a tool that only writes the model's own size still has to do: resize and encode again."""
    source = bench.work / f"{model}-{tool}.mkv"
    target = bench.work / f"{model}-{tool}-{PRODUCT_HEIGHT}.mkv"
    state = wait_for_card(bench.gpu)
    began = time.monotonic()
    output(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-vf",
            f"scale=-2:{PRODUCT_HEIGHT}:flags=lanczos", "-c:v", "hevc_nvenc", "-gpu", str(bench.gpu),
            "-preset", "p6", "-rc", "vbr", "-cq", str(QUALITY), "-b:v", "0", str(target)])  # fmt: skip
    return {**state, "seconds": round(time.monotonic() - began, 2)}


def ours_at_product_size(bench: Bench, model: str, runs: int) -> list[dict]:
    width, height = size_of(bench.work / clip_name(model))
    wide = round(width * PRODUCT_HEIGHT / height / 2) * 2
    rows = []
    for _ in range(runs):
        state = wait_for_card(bench.gpu)
        began = time.monotonic()
        bench.docker(
            RUNNER,
            *ours_arguments(model, f"{model}-ours-{PRODUCT_HEIGHT}.mkv", wide, PRODUCT_HEIGHT),
        )
        rows.append({**state, "seconds": round(time.monotonic() - began, 2)})
    return rows


def parse_metrics(text: str) -> dict:
    """Of ffmpeg's psnr and ssim filters: over all pictures, and the worst picture's PSNR."""
    psnr = re.search(r"PSNR .*?average:(\S+) min:(\S+)", text)
    ssim = re.search(r"SSIM .*?All:([\d.]+)", text)
    if not psnr or not ssim:
        raise ValueError("ffmpeg gave no PSNR or SSIM")
    return {"psnr": float(psnr[1]), "min_psnr": float(psnr[2]), "ssim": float(ssim[1])}


def as_rgb(matrix: str) -> str:
    return (f"settb=AVTB,setpts=N,scale=in_color_matrix={matrix}:in_range=tv:out_range=pc"
            ":flags=accurate_rnd+full_chroma_int,format=gbrp")  # fmt: skip


def against(video: Path, reference: Path) -> dict:
    """PSNR and SSIM in RGB, each file read with the colour matrix that it says it has."""
    found, wanted = probe(video), probe(reference)
    graph = (f"[0:v]{as_rgb(found['matrix'])},split[a][c];[1:v]{as_rgb(wanted['matrix'])},split[b][d];"
             "[a][b]psnr=shortest=1;[c][d]ssim=shortest=1")  # fmt: skip
    text = output(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-i", str(reference),
                   "-lavfi", graph, "-f", "null", "-"])  # fmt: skip
    return {**parse_metrics(text), "frames": found["frames"], "of": wanted["frames"]}


def crop(bench: Bench, model: str, videos: dict[str, Path], number: int) -> None:
    """The middle of one picture from each file, side by side, in the order of the name."""
    inputs, chains = [], []
    for index, video in enumerate(videos.values()):
        inputs += ["-i", str(video)]
        chains.append(f"[{index}:v]select=eq(n\\,{number}),{as_rgb(probe(video)['matrix'])},"
                      f"crop=iw/4:ih/4[v{index}]")  # fmt: skip
    stack = "".join(f"[v{i}]" for i in range(len(videos))) + f"hstack=inputs={len(videos)}"
    target = bench.crops / f"{model}-frame{number}-{'_'.join(videos)}.png"
    output(["ffmpeg", "-nostdin", "-v", "error", "-y", *inputs, "-filter_complex",
            f"{';'.join(chains)};{stack}", "-frames:v", "1", str(target)])  # fmt: skip


def engine_fidelity(bench: Bench, model: str, clip: str, every: int) -> dict:
    """trtvideo's engines themselves against the model, apart from its colour conversion and encoder."""
    bench.docker(RUNNER, "/tools/in_runner.py", "tensors", f"/work/{clip}", model, str(every),
                 "/work/tensors", entrypoint="python")  # fmt: skip
    engines = [f"/work/engines/{model}-{precision}.engine" for precision in ("fp16", "fp32")]
    text = bench.docker(
        TRTVIDEO, "/tools/in_trtvideo.py", "/work/tensors", *engines, entrypoint="python"
    )
    shutil.rmtree(bench.work / "tensors")
    return json.loads(text.strip().splitlines()[-1])


def pictures(bench: Bench, model: str, every: int) -> dict:
    scale = MODELS[model][0]
    clip = bench.work / clip_name(model)
    width, height = (scale * side for side in size_of(clip))
    reference = bench.work / f"{model}-reference.mkv"
    bench.docker(RUNNER, "/tools/in_runner.py", "video",
                 *ours_arguments(model, reference.name, width, height, "--lossless"), entrypoint="python")  # fmt: skip
    ours = bench.work / f"{model}-ours-lossless.mkv"
    text = bench.docker(
        RUNNER, *ours_arguments(model, ours.name, width, height, "--lossless", "--check", "0")
    )
    report = report_line(text)
    found: dict = {
        "ours_model": {"route": report["route"]["model"], "check": report["check"],
                       "fell_back": report["model_fell_back"]},
        "files": {"ours lossless": against(ours, reference)},
    }  # fmt: skip
    crops = {"reference": reference, "ours": ours}
    for tool in tools_for(model):
        encoded = bench.work / f"{model}-{tool}.mkv"
        if encoded.exists():
            found["files"][f"{tool} encoded"] = against(encoded, reference)
    if MODELS[model][2]:
        lossless = bench.work / f"{model}-video2x-lossless.mkv"
        bench.docker(
            VIDEO2X,
            *video2x_arguments(model, lossless.name, lossless=True),
            entrypoint="/usr/bin/video2x",
        )
        found["files"]["video2x lossless"] = against(lossless, reference)
        crops["video2x"] = lossless
    theirs = bench.work / f"{model}-trtvideo-fp16.mkv"
    if theirs.exists():
        crops["trtvideo"] = theirs
    found["trtvideo_engines"] = engine_fidelity(bench, model, clip.name, every)
    frames = probe(reference)["frames"]
    for number in (frames // 8, frames // 2, frames * 7 // 8):
        crop(bench, model, crops, number)
    return found


def middle(rows: list[dict], key: str = "seconds") -> float | None:
    values = [row[key] for row in rows if key in row]
    return statistics.median(values) if values else None


def table(results: dict) -> str:
    """Speed: frames per second of the whole run, the median of the runs."""
    lines = [
        "| Model | Tool | Pictures | Seconds (runs) | fps |",
        "| --- | --- | --- | --- | --- |",
    ]
    for model, found in results.items():
        for tool, rows in found.get("speed", {}).items():
            seconds = middle(rows)
            if seconds is None:
                lines.append(f"| `{model}` | {tool} | - | failed | - |")
                continue
            runs = ", ".join(f"{row['seconds']:.1f}" for row in rows if "seconds" in row)
            lines.append(f"| `{model}` | {tool} | {rows[-1].get('frames', '-')} | {runs} "
                         f"| {middle(rows, 'fps'):.1f} |")  # fmt: skip
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("clip", type=Path)
    parser.add_argument("--models", type=Path, required=True, help="the model store (weights)")
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "compare")
    parser.add_argument("--only", default=",".join(MODELS))
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument(
        "--every", type=int, default=20, help="pictures apart, for the engine comparison"
    )
    parser.add_argument("--keep", action="store_true", help="keep the videos that were made")
    args = parser.parse_args()
    for tool in ("docker", "ffmpeg", "ffprobe", "nvidia-smi"):
        if not shutil.which(tool):
            sys.exit(f"error: {tool} is missing")
    bench = Bench(args)
    prepare_clips(bench, args.clip)
    target = args.out / "report.json"
    results: dict = json.loads(target.read_text()) if target.exists() else {}
    for model in args.only.split(","):
        found = results[model] = {}
        build_engines(bench, model)
        found["speed"] = speed(bench, model, args.runs)
        found["ours_product_size"] = ours_at_product_size(bench, model, args.runs)
        found["resize_to_product_size"] = {
            tool: to_product_size(bench, model, tool)
            for tool, rows in found["speed"].items()
            if tool != "ours" and middle(rows) is not None
        }
        found["pictures"] = pictures(bench, model, args.every)
        print(model, json.dumps(found["pictures"]), flush=True)
        target.write_text(json.dumps(results, indent=1))
        if not args.keep:
            for video in bench.work.glob(f"{model}-*.mkv"):
                video.unlink()
    print(table(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
