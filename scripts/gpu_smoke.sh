#!/usr/bin/env bash
# Run every GPU engine on a 2 s generated clip, and two on a photo, and check the results. Needs Docker and an NVIDIA GPU.
# Usage: scripts/gpu_smoke.sh [gpu number] [engine or photo ...]    With names, only those run.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
gpu=${1:-0}
(($#)) && shift
(($#)) || set -- span x2plus anime general x4plus vsr vsr-ultra photo
engines=() with_photos=""
for name in "$@"; do
    if [[ $name == photo ]]; then with_photos=yes; else engines+=("$name"); fi
done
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

# Every way of writing the file that this machine says it can, on the plain resize.
mapfile -t encoders < <("$root/openupscale.sh" encoders)
for line in "${encoders[@]}" "hevc 8 mp4 yes"; do
    read -r codec bits name works <<< "$line"
    [[ $works == yes ]] || continue
    container=mkv
    [[ $name != mp4 ]] || container=mp4
    out="$work/$codec-$bits-$container"
    set +e
    "$root/openupscale.sh" upscale "$work/in/in.avi" -o "$out" --height 720 --gpu "$gpu" --model lanczos \
        --motion progressive --codec "$codec" --bits "$bits" --container "$container" > /dev/null
    got=$(ffprobe -v error -count_frames -select_streams v:0 \
        -show_entries stream=codec_name,pix_fmt,nb_read_frames -of csv=p=0 "$out/in.720p.$container")
    set -e
    if [[ $got == "${codec%-cpu},yuv420p$( ((bits == 8)) || echo 10le),50" ]]; then
        echo "ok   $codec $bits-bit in $container ($name)"
    else
        echo "FAIL $codec $bits-bit in $container ($name): got ${got:-nothing}" >&2
        failed=1
    fi
done

[[ $with_photos ]] || exit "$failed"
# Photos: a picture through the default model and through a cleaning one first, against the plain resize.
mkdir "$work/photos"
ffmpeg -nostdin -v error -f lavfi -i testsrc=size=900x700 -frames:v 1 "$work/photos/a.png"
"$root/openupscale.sh" photo "$work/photos" -o "$work/photo-lanczos" --engine lanczos --gpu "$gpu"
for options in "x4plus" "webphoto --clean jpeg"; do
    read -r -a words <<< "$options"
    out="$work/photo-${words[0]}"
    set +e
    "$root/openupscale.sh" photo "$work/photos" -o "$out" --gpu "$gpu" --engine "${words[@]}"
    got=$(ffprobe -v error -show_entries stream=width,height -of csv=p=0 "$out/a.2x.${words[0]}.png")
    ssim=$(ffmpeg -nostdin -hide_banner -i "$out/a.2x.${words[0]}.png" -i "$work/photo-lanczos/a.2x.lanczos.png" \
        -lavfi ssim -f null - 2>&1 | sed -n 's/.*SSIM.* All:\([0-9.]*\).*/\1/p')
    set -e
    if [[ $got == "1800,1400" ]] && awk -v s="${ssim:-0}" 'BEGIN { exit !(s > 0.5) }'; then
        echo "ok   photo with $options: $got, similarity to plain resize $ssim"
    else
        echo "FAIL photo with $options: expected 1800,1400 and similarity over 0.5, got ${got:-nothing} and ${ssim:-none}" >&2
        failed=1
    fi
done
exit "$failed"
