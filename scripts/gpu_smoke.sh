#!/usr/bin/env bash
# Run every GPU engine on a 2 s generated clip and check the result. Needs Docker and an NVIDIA GPU.
# Usage: scripts/gpu_smoke.sh [gpu number]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
gpu=${1:-0}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

nvidia-smi --query-gpu=index,name,memory.used,utilization.gpu --format=csv
ffmpeg -nostdin -v error -f lavfi -i testsrc=size=320x240:rate=25:duration=2 \
    -c:v mpeg4 -q:v 3 "$work/in.avi"

failed=0
for model in realesr-animevideov3 realesrgan-plus; do
    "$root/openupscale.sh" upscale "$work/in.avi" -o "$work/$model" --height 720 --gpu "$gpu" \
        --model "$model" --motion progressive
    got=$(ffprobe -v error -count_frames -select_streams v:0 \
        -show_entries stream=width,height,nb_read_frames -of csv=p=0 "$work/$model/in.720p.mkv")
    if [[ $got == "960,720,50" ]]; then
        echo "ok   $model: $got"
    else
        echo "FAIL $model: expected 960,720,50 got $got" >&2
        failed=1
    fi
done
exit "$failed"
