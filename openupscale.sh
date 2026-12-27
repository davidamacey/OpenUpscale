#!/usr/bin/env bash
# OpenUpscale: upscale old video. The model runner (runner/, in Docker) makes the picture, ffmpeg the rest.
set -euo pipefail

VIDEO_RE='\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv)$'
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Images, model store and the checks behind setup and doctor.
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
engines='lanczos|span|x2plus|anime|general|x4plus|realesr-animevideov3|realesrgan-plus|vsr|vsr-ultra'
# "local" runs the runner in this process's environment: the web app's worker is already inside that image.
runner_mode=${OPENUPSCALE_RUNNER:-docker}

height=1080
model="anime"
gpu="${OPENUPSCALE_GPU:-0}"
out_dir="$ROOT/output"
motion="auto"
parity="auto"
seconds=10
models="lanczos,anime,x4plus"
quality=20
start=300
length=0
dry_run=0
isolated_status=0 # set by upscale_isolated
gpu_given=""      # doctor checks the web app's card unless --gpu names one

# shellcheck source=scripts/motion.sh
source "$ROOT/scripts/motion.sh"
# shellcheck source=scripts/compare.sh
source "$ROOT/scripts/compare.sh"
# shellcheck source=scripts/doctor.sh
source "$ROOT/scripts/doctor.sh"
# shellcheck source=scripts/help.sh
source "$ROOT/scripts/help.sh"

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

check_model() { # check_model <name>
    [[ $1 =~ ^($engines)$ ]] || die "unknown model: $1"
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

# run_engine <source> <finished video> <width>: the picture at its final size, encoded once.
run_engine() {
    local args=(--engine "$model" --width "$3" --height "$height" --quality "$quality"
        --matrix "$(source_matrix "$1")" --encoder "${OPENUPSCALE_ENCODER:-auto}"
        --check "${OPENUPSCALE_CHECK:-8}")
    # TensorRT engines are built here on first use. Without a folder to write to, the models run in PyTorch.
    mkdir -p "$engine_cache" 2> /dev/null || true
    if [[ $runner_mode == local ]]; then
        CUDA_VISIBLE_DEVICES=$gpu python3 "$ROOT/runner/upscale_frames.py" "${args[@]}" \
            --models "$model_store" --engines "$engine_cache" --input "$1" --output "$2"
    else
        docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video \
            --network none --user "$(id -u):$(id -g)" \
            -v "$model_store:/models:ro" -v "$engine_cache:/engines" -v "$work:/work" "$runner_image" \
            "${args[@]}" --input "/work/${1##*/}" --output "/work/${2##*/}"
    fi
}

# add_streams <finished video> <source> <result>: the source's audio, subtitles, chapters and tags beside the
# new picture. Nothing is encoded here except audio and subtitles that mkv cannot hold.
add_streams() {
    local start
    # ffmpeg would move each input to zero on its own, and so the sound against a picture that starts later.
    start=$(ffprobe -v error -show_entries format=start_time -of default=nw=1:nk=1 "$2")
    [[ $start =~ ^-?[0-9.]+$ ]] || start=0
    set_stream_args "$2"
    ffmpeg -nostdin -v error -y -copyts -i "$1" -i "$2" -map 0:v:0 -map '1:a?' -map '1:s?' \
        -map_chapters 1 -map_metadata 1 -c:v copy "${stream_args[@]}" \
        -output_ts_offset "$(awk -v s="$start" 'BEGIN { print -s }')" "$3"
}

# need <tool>...: stop with a plain message before something fails half way.
need() {
    local tool
    for tool in "$@"; do
        command -v "$tool" > /dev/null || die "$tool is not installed (see ./openupscale.sh doctor)"
    done
}

require_video() { # require_video <file>
    [[ -n $(probe "$1" width 2> /dev/null) ]] \
        || die "cannot read a video stream from $1 (damaged, not a video, or not readable)"
}

cmd_info() {
    [[ -f $1 ]] || die "not a file: $1"
    require_video "$1"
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
    [[ -f $ROOT/.env ]] || die "the web app is not set up: run ./setup-openupscale.sh --web"
    need docker
    cd "$ROOT"
    case $action in
        start)
            ! database_not_copied || die "the database is still in PostgreSQL 17: run scripts/migrate_pg17_to_18.sh"
            [[ -s $(secrets_dir)/db_password ]] || "$ROOT/scripts/make_secrets.sh"
            local engines
            engines=$(env_value ENGINE_CACHE_DIR)
            mkdir -p "${engines:-$(env_value MODEL_STORE_DIR)/engines}"
            docker compose up -d "$@"
            ;;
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
    local in=$1 out=$2 w pre=() found filter
    require_video "$in"
    w=$(target_width "$in" "$height")
    if ((dry_run)); then
        echo "plan: $in -> $out (${w}x${height}, model ${model})"
        return 0
    fi
    if [[ -e $out ]]; then
        echo "skip (already done): $out"
        return 0
    fi
    if [[ $runner_mode != local ]]; then
        need docker
        has_image "$runner_image" \
            || die "no $runner_image image: run ./setup-openupscale.sh (or scripts/build_runner.sh)"
    fi
    [[ $model != vsr* ]] || (($(display_height "$in") >= 360)) \
        || echo "note: NVIDIA advises at least 360 lines for $model" >&2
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
    run_engine "$source" "$work/picture.mkv" "$w"
    add_streams "$work/picture.mkv" "$source" "$work/final.mkv"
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
    # setup has its own options.
    if [[ $command == setup ]]; then
        exec "$ROOT/setup-openupscale.sh" "$@"
    fi
    if [[ $command == help || $command == -h || $command == --help ]]; then
        if (($#)); then command_help "$1"; else usage; fi
        return
    fi
    local arg
    for arg in "$@"; do
        if [[ $arg == --help || $arg == -h ]]; then
            command_help "$command"
            return
        fi
    done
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
                    --gpu) gpu=$2 gpu_given=1 ;;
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
            -*) die "unknown option: $1 (see ./openupscale.sh help $command)" ;;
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
    [[ $gpu =~ ^[0-9]+$ ]] || die "--gpu must be a GPU number, as nvidia-smi lists them"
    [[ $start =~ ^[0-9]+$ ]] || die "--start must be a number of seconds"
    [[ $quality =~ ^[0-9]+$ ]] || die "--quality must be a number"
    check_model "$model"

    case $command in
        doctor) cmd_doctor ;;
        info | preview | upscale | compare)
            [[ -n $target ]] || die "$command needs a file (see ./openupscale.sh help $command)"
            need ffmpeg ffprobe
            "cmd_$command" "$target"
            ;;
        *) die "unknown command: $command (try help)" ;;
    esac
}

main "$@"
