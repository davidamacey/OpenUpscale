import argparse
import os
import subprocess
from pathlib import Path

# Supported video extensions
VIDEO_EXTS = {'.mp4', '.mov', '.mkv', '.avi', '.flv', '.m4v'}

def run_docker(input_path: Path, output_path: Path):
    print(f"Upscaling: {input_path.name}")
    
    cmd = [
        "docker", "run", "--rm", "-it",
        "--gpus", "2",
        "--runtime", "nvidia",
        "-v", f"{input_path.parent}:/input",
        "-v", f"{output_path.parent}:/output",
        "ghcr.io/k4yt3x/video2x:6.4.0",
        "-i", f"/input/{input_path.name}",
        "-o", f"/output/{output_path.name}",
        "-p", "realesrgan",
        "--realesrgan-model", "realesrgan-plus",
        "-s", "2",
        # "-a", "nvdec",  # Hardware decode
        "-c", "libx264rgb",
        "-e", "crf=18",
        "-e", "preset=slow",
        "-e", "tune=film"
    ]
    
    subprocess.run(cmd, check=True)

def main(input_dir: str, output_dir: str):
    input_path = Path(input_dir).resolve()
    output_path = Path(output_dir).resolve()
    output_path.mkdir(parents=True, exist_ok=True)

    for video_file in input_path.rglob("*"):
        if video_file.suffix.lower() not in VIDEO_EXTS:
            continue

        out_file = output_path / f"{video_file.stem}_upscaled.mp4"
        if out_file.exists():
            print(f"[✓] Skipping (already exists): {out_file.name}")
            continue

        try:
            run_docker(video_file, out_file)
        except subprocess.CalledProcessError:
            print(f"[!] Failed to upscale: {video_file.name}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch upscale videos using Video2X in Docker")
    parser.add_argument("--input-dir", required=True, help="Directory containing videos to upscale")
    parser.add_argument("--output-dir", required=True, help="Where to save upscaled videos")
    args = parser.parse_args()

    main(args.input_dir, args.output_dir)
