#!/usr/bin/env bash
# OpenUpscale: upscale old video with Real-ESRGAN (video2x in Docker) and ffmpeg.
set -euo pipefail

IMAGE="ghcr.io/k4yt3x/video2x@sha256:e21b6893269b4cb6f5603802726fd7537be241f6b39217b73530478861acbca1"
VIDEO_RE='\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv)$'
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Local paths (model store) live in config.local, which git ignores.
# shellcheck source=/dev/null
[[ -f $ROOT/config.local ]] && source "$ROOT/config.local"
model_store=${MODEL_STORE_DIR:-$ROOT/weights}
# Built by scripts/build_runner.sh; runs the models that video2x does not ship.
runner_image=${OPENUPSCALE_RUNNER_IMAGE:-openupscale-runner:local}
runner_engines='span|x2plus|anime|general|vsr|vsr-ultra'
# "local" runs the runner in this process's environment: the web app's worker is already inside that image.
runner_mode=${OPENUPSCALE_RUNNER:-docker}

height=1080
model="realesr-animevideov3"
gpu="${OPENUPSCALE_GPU:-0}"
out_dir="$ROOT/output"
motion="auto"
parity="auto"
seconds=10
models="lanczos,realesr-animevideov3,realesrgan-plus"
quality=20
start=300
length=0
dry_run=0
isolated_status=0 # set by upscale_isolated

# shellcheck source=scripts/motion.sh
source "$ROOT/scripts/motion.sh"
# shellcheck source=scripts/compare.sh
source "$ROOT/scripts/compare.sh"

usage() {
    cat << 'EOF'
OpenUpscale: make old SD video sharper and bigger.

  ./openupscale.sh setup                     check Docker, GPU and ffmpeg; pull the image
  ./openupscale.sh start|stop|status|logs    the web app (first time: ./setup-openupscale.sh)
  ./openupscale.sh info    <file>            show size, shape and interlacing
  ./openupscale.sh preview <file> [options]  30 s sample plus a side-by-side picture
  ./openupscale.sh upscale <file|folder> [options]
  ./openupscale.sh compare <file> [options]  blind test of several engines on one excerpt

Options
  -o DIR             output folder (default: ./output)
  --height N         480, 720, 1080 (default) or 2160
  --gpu N            GPU number (default 0, or OPENUPSCALE_GPU)
  --model NAME       lanczos (plain resize, no model: the control)
                     realesr-animevideov3 (default), realesrgan-plus (very slow): video2x
                     span, x2plus, anime, general, vsr, vsr-ultra: our runner (docs/testing.md)
  --models A,B       engines for compare (default: all three)
  --seconds N        length of each compare excerpt (default 10)
  --motion M         auto (default), progressive, ivtc, match or bob
  --parity P         auto (default), tff or bff
  --quality N        encoder quality, lower is better (default 20)
  --start SEC        where a preview or compare begins (default 300)
  --dry-run          print what would happen, change nothing

Audio and subtitles are copied (converted only if mkv cannot hold them). Source files are never modified, and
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

# Degrees a player turns the picture (phones record sideways and add this).
rotation() { # rotation <file>
    local r
    r=$(ffprobe -v error -select_streams v:0 -show_entries stream_side_data=rotation -of default=nw=1:nk=1 "$1" | head -n 1)
    echo "${r:-0}"
}

# Height of the picture as shown.
display_height() { # display_height <file>
    local r
    r=$(rotation "$1")
    if ((r % 180 == 0)); then probe "$1" height; else probe "$1" width; fi
}

# Output width that keeps the picture's shape, including non-square DVD pixels.
target_width() { # target_width <file> <height>
    local w h sar r
    w=$(probe "$1" width)
    h=$(probe "$1" height)
    sar=$(probe "$1" sample_aspect_ratio)
    r=$(rotation "$1")
    [[ -n $w && -n $h ]] || die "no video stream in $1"
    [[ $sar =~ ^[1-9][0-9]*:[1-9][0-9]*$ ]] || sar="1:1"
    ((r % 180 == 0)) || { local t=$w && w=$h && h=$t && sar="${sar#*:}:${sar%:*}"; }
    awk -v w="$w" -v h="$h" -v n="${sar%:*}" -v d="${sar#*:}" -v th="$2" \
        'BEGIN { printf "%d\n", int(w * n / d * th / h / 2 + 0.5) * 2 }'
}

# Colour matrix of the source. Untagged SD is BT.601, untagged HD is BT.709.
source_matrix() { # source_matrix <file>
    case $(probe "$1" color_space) in
        bt709) echo bt709 ;;
        smpte170m | bt470bg) echo bt601 ;;
        *) if (($(probe "$1" height) > 576)); then echo bt709; else echo bt601; fi ;;
    esac
}

# Sets stream_args: copy audio and subtitles, converting only what mkv cannot hold.
set_stream_args() { # set_stream_args <file>
    local codecs
    codecs=$(ffprobe -v error -show_entries stream=codec_name -of default=nw=1:nk=1 "$1")
    stream_args=(-c:a copy -c:s copy)
    if grep -qxE 'pcm_dvd|pcm_bluray|pcm_s8|adpcm_ima_qt' <<< "$codecs"; then stream_args[1]=flac; fi
    if grep -qx mov_text <<< "$codecs"; then stream_args[3]=srt; fi
}

video_packets() { # video_packets <file>
    ffprobe -v error -select_streams v:0 -count_packets -show_entries stream=nb_read_packets -of csv=p=0 "$1" \
        | head -n 1 | tr -dc '0-9'
}

# Refuse a result that lost pictures: an engine or encoder can stop early and still exit 0.
check_result() { # check_result <prepared source> <result>
    local want got
    want=$(video_packets "$1")
    got=$(video_packets "$2")
    ((got * 100 >= want * 98)) || die "output has $got of $want frames, not published"
}

# Model scale factor: the smallest of 2, 3 or 4 that reaches 7/8 of the target height.
# The last few rows come from a plain resize, which is far cheaper than the next model scale.
scale_factor() { # scale_factor <source height> <target height>
    local s=2
    while ((s < 4 && $1 * s * 8 < $2 * 7)); do s=$((s + 1)); done
    echo "$s"
}

check_model() { # check_model <name>
    [[ $1 =~ ^(realesr-animevideov3|realesrgan-plus|lanczos|$runner_engines)$ ]] || die "unknown model: $1"
}

# resolve_motion <file>  ->  "<mode> <parity>", detecting whatever was left on auto
resolve_motion() {
    local mode=$motion order=$parity found
    if [[ $mode == auto || ($order == auto && $mode != progressive) ]]; then
        found=$(detect_motion "$1")
        [[ $mode == auto ]] && mode=${found% *}
        [[ $order == auto ]] && order=${found#* }
    fi
    [[ $order == auto ]] && order=tff
    echo "$mode $order"
}

encoder_args() {
    if [[ ${OPENUPSCALE_ENCODER:-} != x265 ]] && grep -q hevc_nvenc <<< "$(ffmpeg -hide_banner -encoders 2> /dev/null)"; then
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
    local found
    found=$(detect_motion "$1")
    echo "motion: ${found% *} (field order ${found#* })"
}

# The web app. Its containers and settings are described in docker-compose.yml and .env.
cmd_stack() { # cmd_stack <start|stop|status|logs> [service]
    local action=$1
    shift
    [[ -f $ROOT/.env ]] || die "no .env yet: run ./setup-openupscale.sh"
    cd "$ROOT"
    case $action in
        start) docker compose up -d "$@" ;;
        stop) docker compose down "$@" ;; # named volumes are kept
        status) docker compose ps "$@" ;;
        logs) docker compose logs --tail 200 "$@" ;;
    esac
}

stop_on_signals() {
    trap 'exit 130' INT
    trap 'exit 143' TERM
}

# upscale_isolated <input> <output>: one file in a subshell, so a failure does not stop the caller.
# The result is left in isolated_status. Never call upscale_one or this under if, ! or ||:
# bash then ignores every failure inside it.
upscale_isolated() {
    set +e
    (
        set -e
        upscale_one "$@"
    )
    isolated_status=$?
    set -e
}

# upscale_one <input> <output>
upscale_one() {
    local in=$1 out=$2 h w s pre=() enc found filter
    h=$(display_height "$in")
    w=$(target_width "$in" "$height")
    s=$(scale_factor "$h" "$height")
    # The container ships this model at 4x only.
    [[ $model == realesrgan-plus ]] && s=4
    local engine_runs_here=0
    if [[ $model =~ ^($runner_engines)$ ]]; then
        engine_runs_here=1
        # Each of these models has one fixed scale.
        s=2
        [[ $model == anime || $model == general ]] && s=4
    fi
    if ((dry_run)); then
        echo "plan: $in -> $out (${w}x${height}, model ${model} ${s}x)"
        return 0
    fi
    if [[ -e $out ]]; then
        echo "skip (already done): $out"
        return 0
    fi
    if ((engine_runs_here)); then
        [[ $runner_mode == local ]] || docker image inspect "$runner_image" > /dev/null 2>&1 \
            || die "no $runner_image image: run scripts/build_runner.sh"
        [[ $model != vsr* ]] || ((h >= 360)) || echo "note: NVIDIA advises at least 360 lines, this has $h" >&2
    fi
    # Global, so the EXIT trap can still see it.
    work=$(mktemp -d "$(dirname "$out")/.work.XXXXXX")
    trap 'rm -rf -- "$work"' EXIT
    # An interrupted ffmpeg or engine can still exit 0, so stop here rather than publish its output.
    stop_on_signals

    found=$(resolve_motion "$in")
    filter=$(motion_filter "${found% *}" "${found#* }") || die "unknown motion mode: ${found% *}"
    [[ -n $filter ]] && pre=(-vf "$filter")
    echo "motion: ${found% *}"
    # Turn rotated video upright by re-encoding it, so that every engine sees it the same way.
    if (($(rotation "$in") != 0)) && ((${#pre[@]} == 0)); then pre=(-vf null); fi
    ((length > 0)) && pre=(-ss "$start" -t "$length" "${pre[@]}")
    set_stream_args "$in"

    # A lossless intermediate is only needed to deinterlace or to cut a sample.
    local source="$work/source.mkv"
    if ((${#pre[@]})); then
        ffmpeg -nostdin -v error -y -i "$in" -map 0:v:0 -map '0:a?' -map '0:s?' "${pre[@]}" \
            -c:v ffv1 "${stream_args[@]}" "$source"
    else
        cp -- "$in" "$source.${in##*.}"
        source="$source.${in##*.}"
    fi

    echo "upscaling ${in##*/} (${model}, ${w}x${height})"
    local picture="$source" matrix
    matrix=$(source_matrix "$source")
    if ((engine_runs_here)) && [[ $runner_mode == local ]]; then
        CUDA_VISIBLE_DEVICES=$gpu python3 "$ROOT/runner/upscale_frames.py" --engine "$model" --models "$model_store" \
            --input "$source" --output "$work/upscaled.mkv" --matrix "$matrix"
        picture="$work/upscaled.mkv"
    elif ((engine_runs_here)); then
        docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video --network none \
            --user "$(id -u):$(id -g)" -v "$model_store:/models:ro" -v "$work:/work" "$runner_image" \
            --engine "$model" --input "/work/${source##*/}" --output /work/upscaled.mkv --matrix "$matrix"
        picture="$work/upscaled.mkv"
    elif [[ $model != lanczos ]]; then
        docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=all \
            --user "$(id -u):$(id -g)" -v "$work:/work" "$IMAGE" \
            -i "/work/${source##*/}" -o /work/upscaled.mkv -p realesrgan \
            --realesrgan-model "$model" -s "$s" -c libx264 -e crf=12 -e preset=veryfast
        picture="$work/upscaled.mkv"
    fi

    read -r -a enc <<< "$(encoder_args)"
    set_stream_args "$source"
    ffmpeg -nostdin -v error -stats -y -i "$picture" -i "$source" \
        -map 0:v:0 -map '1:a?' -map '1:s?' -map_chapters 1 -map_metadata 1 -vf "scale=${w}:${height}:flags=lanczos:in_color_matrix=${matrix}:out_color_matrix=bt709,setsar=1" \
        "${enc[@]}" -pix_fmt yuv420p -colorspace bt709 "${stream_args[@]}" "$work/final.mkv"
    check_result "$source" "$work/final.mkv"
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
    stop_on_signals
    for f in "${files[@]}"; do
        if [[ -f $input ]]; then rel=$(basename "$f"); else rel=${f#"${input%/}"/}; fi
        rel="${rel%.*}.${height}p.mkv"
        ((dry_run)) || mkdir -p "$(dirname "$out_dir/$rel")"
        upscale_isolated "$f" "$out_dir/$rel"
        if ((isolated_status != 0)); then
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
    if [[ $command =~ ^(start|stop|status|logs)$ ]]; then
        cmd_stack "$command" "$@"
        return
    fi
    while (($#)); do
        case $1 in
            -o | --height | --gpu | --model | --models | --motion | --parity | --seconds | --quality | --start)
                (($# >= 2)) || die "$1 needs a value"
                case $1 in
                    -o) out_dir=$2 ;;
                    --height) height=$2 ;;
                    --gpu) gpu=$2 ;;
                    --model) model=$2 ;;
                    --models) models=$2 ;;
                    --motion) motion=$2 ;;
                    --parity) parity=$2 ;;
                    --seconds) seconds=$2 ;;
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
    [[ $height =~ ^(480|720|1080|2160)$ ]] || die "--height must be 480, 720, 1080 or 2160"
    [[ $motion =~ ^(auto|progressive|ivtc|match|bob)$ ]] || die "--motion must be auto, progressive, ivtc, match or bob"
    [[ $parity =~ ^(auto|tff|bff)$ ]] || die "--parity must be auto, tff or bff"
    [[ $seconds =~ ^[1-9][0-9]*$ ]] || die "--seconds must be a positive number"
    check_model "$model"

    case $command in
        setup) cmd_setup ;;
        info | preview | upscale | compare)
            [[ -n $target ]] || die "$command needs a file"
            "cmd_$command" "$target"
            ;;
        help | -h | --help) usage ;;
        *) die "unknown command: $command (try help)" ;;
    esac
}

main "$@"
