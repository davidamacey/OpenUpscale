#!/usr/bin/env bash
# OpenUpscale: upscale old video with Real-ESRGAN (video2x in Docker) and ffmpeg.
set -euo pipefail

IMAGE="ghcr.io/k4yt3x/video2x@sha256:e21b6893269b4cb6f5603802726fd7537be241f6b39217b73530478861acbca1"
VIDEO_RE='\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv)$'
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

height=1080
model="realesr-animevideov3"
gpu="${OPENUPSCALE_GPU:-0}"
out_dir="$ROOT/output"
deinterlace="auto"
quality=20
start=300
length=0
dry_run=0

usage() {
    cat << 'EOF'
OpenUpscale: make old SD video sharper and bigger.

  ./openupscale.sh setup                     check Docker, GPU and ffmpeg; pull the image
  ./openupscale.sh info    <file>            show size, shape and interlacing
  ./openupscale.sh preview <file> [options]  30 s sample plus a side-by-side picture
  ./openupscale.sh upscale <file|folder> [options]

Options
  -o DIR             output folder (default: ./output)
  --height N         720, 1080 (default) or 2160
  --gpu N            GPU number (default 0, or OPENUPSCALE_GPU)
  --model NAME       realesr-animevideov3 (default, fast) or realesrgan-plus (very slow)
  --deinterlace M    auto (default), on or off
  --quality N        encoder quality, lower is better (default 20)
  --start SEC        where a preview begins (default 300)
  --dry-run          print what would happen, change nothing

Audio and subtitles are copied unchanged. Source files are never modified, and
finished outputs are skipped, so a stopped folder run can simply be started again.
EOF
}

die() {
    echo "error: $*" >&2
    exit 1
}

probe() { # probe <file> <entry>
    ffprobe -v error -select_streams v:0 -show_entries "stream=$2" -of default=nw=1:nk=1 "$1" | head -n 1
}

# Output width that keeps the picture's shape, including non-square DVD pixels.
target_width() { # target_width <file> <height>
    local w h sar
    w=$(probe "$1" width)
    h=$(probe "$1" height)
    sar=$(probe "$1" sample_aspect_ratio)
    [[ -n $w && -n $h ]] || die "no video stream in $1"
    [[ $sar =~ ^[1-9][0-9]*:[1-9][0-9]*$ ]] || sar="1:1"
    awk -v w="$w" -v h="$h" -v n="${sar%:*}" -v d="${sar#*:}" -v th="$2" \
        'BEGIN { printf "%d\n", int(w * n / d * th / h / 2 + 0.5) * 2 }'
}

# Model scale factor: the smallest of 2, 3 or 4 that reaches 7/8 of the target height.
# The last few rows come from a plain resize, which is far cheaper than the next model scale.
scale_factor() { # scale_factor <source height> <target height>
    local s=2
    while ((s < 4 && $1 * s * 8 < $2 * 7)); do s=$((s + 1)); done
    echo "$s"
}

is_interlaced() { # is_interlaced <file>
    local report
    report=$(ffmpeg -nostdin -hide_banner -i "$1" -frames:v 1500 -vf idet -an -f null - 2>&1 \
        | grep 'Multi frame detection' | tail -n 1)
    awk '{ gsub(/:/, ": "); for (i = 1; i < NF; i++) { if ($i == "TFF:") t = $(i + 1);
        if ($i == "BFF:") b = $(i + 1); if ($i == "Progressive:") p = $(i + 1) } }
        END { exit !(t + b > p) }' <<< "$report"
}

encoder_args() {
    if grep -q hevc_nvenc <<< "$(ffmpeg -hide_banner -encoders 2> /dev/null)"; then
        echo "-c:v hevc_nvenc -preset p6 -rc vbr -cq $quality -b:v 0"
    else
        echo "-c:v libx265 -preset medium -crf $quality"
    fi
}

cmd_setup() {
    command -v docker > /dev/null || die "Docker is not installed"
    command -v ffmpeg > /dev/null || die "ffmpeg is not installed"
    command -v nvidia-smi > /dev/null || die "no NVIDIA driver found"
    docker pull "$IMAGE"
    docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=all "$IMAGE" --list-devices
    echo "Ready. Try: ./openupscale.sh preview <some video>"
}

cmd_info() {
    [[ -f $1 ]] || die "not a file: $1"
    ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,sample_aspect_ratio,r_frame_rate:format=duration \
        -of compact "$1"
    if is_interlaced "$1"; then echo "interlaced: yes"; else echo "interlaced: no"; fi
}

# upscale_one <input> <output>
upscale_one() {
    local in=$1 out=$2 h w s pre=() enc
    h=$(probe "$in" height)
    w=$(target_width "$in" "$height")
    s=$(scale_factor "$h" "$height")
    if ((dry_run)); then
        echo "plan: $in -> $out (${w}x${height}, model ${model} ${s}x)"
        return 0
    fi
    if [[ -e $out ]]; then
        echo "skip (already done): $out"
        return 0
    fi
    # Global, so the EXIT trap can still see it.
    work=$(mktemp -d "$(dirname "$out")/.work.XXXXXX")
    trap 'rm -rf -- "$work"' EXIT

    [[ $deinterlace == on ]] && pre=(-vf "bwdif=mode=send_frame")
    if [[ $deinterlace == auto ]] && is_interlaced "$in"; then pre=(-vf "bwdif=mode=send_frame"); fi
    ((length > 0)) && pre=(-ss "$start" -t "$length" "${pre[@]}")

    # A lossless intermediate is only needed to deinterlace or to cut a sample.
    local source="$work/source.mkv"
    if ((${#pre[@]})); then
        ffmpeg -nostdin -v error -y -i "$in" -map 0:v:0 -map '0:a?' -map '0:s?' "${pre[@]}" \
            -c:v ffv1 -c:a copy -c:s copy "$source"
    else
        cp -- "$in" "$source.${in##*.}"
        source="$source.${in##*.}"
    fi

    echo "upscaling ${in##*/} (${s}x, then ${w}x${height})"
    docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=all \
        --user "$(id -u):$(id -g)" -v "$work:/work" "$IMAGE" \
        -i "/work/${source##*/}" -o /work/upscaled.mkv -p realesrgan \
        --realesrgan-model "$model" -s "$s" -c libx264 -e crf=12 -e preset=veryfast

    read -r -a enc <<< "$(encoder_args)"
    ffmpeg -nostdin -v error -stats -y -i "$work/upscaled.mkv" -i "$source" \
        -map 0:v:0 -map '1:a?' -map '1:s?' -vf "scale=${w}:${height}:flags=lanczos,setsar=1" \
        "${enc[@]}" -pix_fmt yuv420p -c:a copy -c:s copy "$work/final.mkv"
    mv -- "$work/final.mkv" "$out"
    rm -rf -- "$work"
    trap - EXIT
    echo "done: $out"
}

# Refuse to write inside the folder being read, so a library can never be changed.
check_output_dir() { # check_output_dir <input>
    local src out
    src=$(realpath -- "$1")
    [[ -f $src ]] && src=$(dirname "$src")
    out=$(realpath -m -- "$out_dir")
    [[ $out/ != "$src"/* ]] || die "output folder must not be inside the source folder: $src"
}

cmd_upscale() {
    local input=$1 files=() f rel failed=0
    [[ -e $input ]] || die "no such file or folder: $input"
    check_output_dir "$input"
    if [[ -f $input ]]; then
        files=("$input")
    else
        mapfile -d '' files < <(find "$input" -type f -regextype posix-extended -iregex ".*$VIDEO_RE" -print0 | sort -z)
    fi
    ((${#files[@]})) || die "no video files in $input"
    for f in "${files[@]}"; do
        if [[ -f $input ]]; then rel=$(basename "$f"); else rel=${f#"${input%/}"/}; fi
        rel="${rel%.*}.${height}p.mkv"
        ((dry_run)) || mkdir -p "$(dirname "$out_dir/$rel")"
        # A subshell so one bad file does not stop the folder.
        if ! (upscale_one "$f" "$out_dir/$rel"); then
            echo "failed: $f" >&2
            failed=$((failed + 1))
        fi
    done
    ((failed == 0)) || die "$failed of ${#files[@]} files failed"
}

cmd_preview() {
    local input=$1 name out
    [[ -f $input ]] || die "preview needs one video file"
    check_output_dir "$input"
    name=$(basename "${input%.*}")
    out="$out_dir/previews/$name.${height}p.mkv"
    length=30
    ((dry_run)) || mkdir -p "$out_dir/previews"
    rm -f -- "$out"
    upscale_one "$input" "$out"
    ((dry_run)) && return 0
    # Left: plain resize. Right: OpenUpscale.
    local w
    w=$(target_width "$input" "$height")
    ffmpeg -nostdin -v error -y -ss "$((start + 10))" -i "$input" -ss 10 -i "$out" -filter_complex \
        "[0:v]scale=${w}:${height}:flags=bicubic,setsar=1[a];[a][1:v]hstack" \
        -frames:v 1 "${out%.mkv}.compare.png"
    echo "compare: ${out%.mkv}.compare.png"
}

main() {
    local command=${1:-help} target=""
    shift || true
    while (($#)); do
        case $1 in
            -o | --height | --gpu | --model | --deinterlace | --quality | --start)
                (($# >= 2)) || die "$1 needs a value"
                case $1 in
                    -o) out_dir=$2 ;;
                    --height) height=$2 ;;
                    --gpu) gpu=$2 ;;
                    --model) model=$2 ;;
                    --deinterlace) deinterlace=$2 ;;
                    --quality) quality=$2 ;;
                    --start) start=$2 ;;
                esac
                shift 2
                ;;
            --dry-run)
                dry_run=1
                shift
                ;;
            -*) die "unknown option: $1" ;;
            *)
                [[ -z $target ]] || die "only one input is allowed"
                target=$1
                shift
                ;;
        esac
    done
    [[ $height =~ ^(720|1080|2160)$ ]] || die "--height must be 720, 1080 or 2160"
    [[ $deinterlace =~ ^(auto|on|off)$ ]] || die "--deinterlace must be auto, on or off"

    case $command in
        setup) cmd_setup ;;
        info | preview | upscale)
            [[ -n $target ]] || die "$command needs a file"
            "cmd_$command" "$target"
            ;;
        help | -h | --help) usage ;;
        *) die "unknown command: $command (try help)" ;;
    esac
}

main "$@"
