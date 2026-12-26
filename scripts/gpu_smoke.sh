#!/usr/bin/env bash
# Run every GPU engine on a 2 s generated clip and check the result. Needs Docker and an NVIDIA GPU.
# Usage: scripts/gpu_smoke.sh [gpu number] [engine ...]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
gpu=${1:-0}
(($#)) && shift
engines=("$@")
((${#engines[@]})) || engines=(realesr-animevideov3 realesrgan-plus span x2plus anime general vsr vsr-ultra)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

nvidia-smi --query-gpu=index,name,memory.used,utilization.gpu --format=csv
# The clip gets its own folder: openupscale.sh refuses to write inside the source folder.
mkdir "$work/in"
ffmpeg -nostdin -v error -f lavfi -i testsrc=size=320x240:rate=25:duration=2 \
    -c:v mpeg4 -q:v 3 "$work/in/in.avi"
# A plain resize is the reference: an engine that returns black or garbage is far from it.
"$root/openupscale.sh" upscale "$work/in/in.avi" -o "$work/lanczos" --height 720 --gpu "$gpu" \
    --model lanczos --motion progressive

failed=0
for model in "${engines[@]}"; do
    # One engine failing must not hide the result of the others.
    set +e
    "$root/openupscale.sh" upscale "$work/in/in.avi" -o "$work/$model" --height 720 --gpu "$gpu" \
        --model "$model" --motion progressive
    status=$?
    set -e
    if ((status != 0)); then
        echo "FAIL $model: did not run" >&2
        failed=1
        continue
    fi
    got=$(ffprobe -v error -count_frames -select_streams v:0 \
        -show_entries stream=width,height,nb_read_frames -of csv=p=0 "$work/$model/in.720p.mkv")
    ssim=$(ffmpeg -nostdin -hide_banner -i "$work/$model/in.720p.mkv" -i "$work/lanczos/in.720p.mkv" \
        -lavfi ssim -f null - 2>&1 | sed -n 's/.*SSIM.* All:\([0-9.]*\).*/\1/p')
    if [[ $got == "960,720,50" ]] && awk -v s="${ssim:-0}" 'BEGIN { exit !(s > 0.5) }'; then
        echo "ok   $model: $got, similarity to plain resize $ssim"
    else
        echo "FAIL $model: expected 960,720,50 and similarity over 0.5, got $got and ${ssim:-none}" >&2
        failed=1
    fi
done
exit "$failed"
