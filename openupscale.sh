#!/usr/bin/env bash
# OpenUpscale: upscale old video. The model runner (runner/, in Docker) makes the picture, ffmpeg the rest.
set -euo pipefail

# The same list as in backend/app/services/media.py.
VIDEO_RE='\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv|vob|3gp|mts|m2ts|dv|mod|tod|flv|asf|webm|m2v)$'
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Images, model store and the checks behind setup and doctor.
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
engines='lanczos|span|x2plus|anime|general|x4plus|realesr-animevideov3|realesrgan-plus|vsr|vsr-ultra'
engines+='|seedvr2-3b|seedvr2-7b'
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
start=300
start_given=0
length=0
aspect="source"
force=0
blind=0 # compare: no file says which model made it
dry_run=0
isolated_status=0 # set by upscale_isolated
gpu_given=""      # doctor checks the web app's card unless --gpu names one

# shellcheck source=scripts/motion.sh
source "$ROOT/scripts/motion.sh"
# shellcheck source=scripts/cleanup.sh
source "$ROOT/scripts/cleanup.sh"
# shellcheck source=scripts/output.sh
source "$ROOT/scripts/output.sh"
# shellcheck source=scripts/place.sh
source "$ROOT/scripts/place.sh"
# shellcheck source=scripts/compare.sh
source "$ROOT/scripts/compare.sh"
# shellcheck source=scripts/doctor.sh
source "$ROOT/scripts/doctor.sh"
# shellcheck source=scripts/help.sh
source "$ROOT/scripts/help.sh"
# shellcheck source=scripts/own_models.sh
source "$ROOT/scripts/own_models.sh"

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

# Output width that keeps the picture's shape, including non-square DVD pixels. Encoders want even numbers, so much
# 16:9 video has 624x350 or 624x352 pixels: a line from 16:9 or 4:3 is that shape, not one 6 pixels off on the screen.
target_width() { # target_width <file> <height>
    local w h sar r
    w=$(probe "$1" width)
    h=$(probe "$1" height)
    sar=$(probe "$1" sample_aspect_ratio)
    r=$(rotation "$1")
    [[ -n $w && -n $h ]] || die "no video stream in $1"
    [[ $sar =~ ^[1-9][0-9]*:[1-9][0-9]*$ ]] || sar="1:1"
    ((r % 180 == 0)) || { local t=$w && w=$h && h=$t && sar="${sar#*:}:${sar%:*}"; }
    # A wrong shape in the file: the whole picture is shown as 4:3 or 16:9 instead. In hundreds, so that a line of it is
    # not a third of the picture below.
    [[ $aspect == source ]] || { w=${aspect%:*}00 && h=${aspect#*:}00 && sar="1:1"; }
    awk -v w="$w" -v h="$h" -v n="${sar%:*}" -v d="${sar#*:}" -v th="$2" \
        'function near(a, b,  off) { off = x * b - y * a; return off <= d * a && -off <= d * a }
        BEGIN {
            x = w * n; y = h * d
            if (near(16, 9)) { x = 16; y = 9 } else if (near(4, 3)) { x = 4; y = 3 }
            printf "%d\n", int(x * th / y / 2 + 0.5) * 2
        }'
}

# Colour matrix of the source. Untagged SD is BT.601, untagged HD is BT.709.
source_matrix() { # source_matrix <file>
    case $(probe "$1" color_space) in
        bt709) echo bt709 ;;
        smpte170m | bt470bg) echo bt601 ;;
        *) if (($(probe "$1" height) > 576)); then echo bt709; else echo bt601; fi ;;
    esac
}

# The picture has the asked height or width already, so a model has nothing to add.
is_big_enough() { # is_big_enough <file>
    local h
    h=$(display_height "$1")
    ((h >= height || $(target_width "$1" "$h") * 9 >= height * 16))
}

note_odd_shape() { # note_odd_shape <file> <width>
    [[ $aspect == source ]] && (($2 * 100 > height * 142 && $2 * 100 < height * 164)) || return 0
    echo "note: ${1##*/} is ${2}x$height, neither 4:3 nor 16:9: if people look too wide, add --aspect 4:3"
}

check_model() { # check_model <name>
    [[ $1 =~ ^($engines)$ ]] || has_own_model "$1" || die "unknown model: $1"
}

# SeedVR2 needs libraries that the others cannot run with.
image_of() { # image_of <model>
    if [[ $1 == seedvr2-* ]]; then echo "$seedvr_image"; else echo "$runner_image"; fi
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

# Adds to mounts. Not -v, which splits a path at every colon; quoted, since --mount splits at commas.
mount_path() { # mount_path <host file or folder> <container path> [readonly]
    mounts+=(--mount "type=bind,\"src=${1//\"/\"\"}\",dst=$2${3:+,$3}")
}

# What the runner cannot turn: other angles than a quarter, and pictures that are also mirrored.
odd_turn() { # odd_turn <file>
    local r
    r=$(rotation "$1")
    ((r != 0)) || return 1
    ((r % 90 == 0)) || return 0
    # The matrix that places the picture; its determinant is negative when it mirrors.
    ffprobe -v error -select_streams v:0 -show_entries stream_side_data=displaymatrix -of default=nw=1:nk=1 "$1" \
        | awk '/^[0-9]+:/ { row[n++] = $2 " " $3 } END { split(row[0], a); split(row[1], b)
            exit !(a[1] * b[2] - a[2] * b[1] < 0) }'
}

# Discs and camcorders join recordings whose clocks each begin again. ffmpeg makes one clock of them; the runner,
# which keeps every time, cannot write them.
clock_restarts() { # clock_restarts <file>
    [[ ${1,,} =~ \.(vob|mpg|mpeg|ts|mts|m2ts|mod|tod)$ ]] || return 1
    ffprobe -v error -select_streams v:0 -show_entries packet=dts_time -of csv=p=0 "$1" \
        | awk -F, '$1 != "" && $1 != "N/A" { if (seen++ && $1 + 0 < last) back = 1; last = $1 + 0 } END { exit !back }'
}

# run_engine <source> <finished video> <width> <mode> <parity>: the picture repaired, at its final size, encoded once.
run_engine() {
    local filters turn
    filters=$(picture_filters "$4" "$5")
    turn=$(rotation "$1")
    local args=(--engine "$model" --width "$3" --height "$height" --quality "$quality"
        --codec "$codec" --bits "$bits"
        --matrix "$(source_matrix "$1")" --encoder "${OPENUPSCALE_ENCODER:-auto}"
        --check "${OPENUPSCALE_CHECK:-8}" --decode "${OPENUPSCALE_DECODE:-cpu}"
        --filters "$filters" --yields "$(motion_yield "$4")" --turn "$(((turn % 360 + 360) % 360))")
    ! has_clean grain || args+=(--grain)
    # TensorRT engines are built here on first use. Without a folder to write to, the models run in PyTorch.
    mkdir -p "$engine_cache" 2> /dev/null || true
    if [[ $runner_mode == local ]]; then
        python3 "$ROOT/runner/upscale_frames.py" "${args[@]}" \
            --models "$model_store" --engines "$engine_cache" --input "$1" --output "$2"
    else
        local mounts=() groups=() group source name=${1##*/}
        # Read where it is. The name is ours, since Docker's options give some characters a meaning.
        source=/source/source
        [[ $name != *.* ]] || source+=".${name##*.}"
        mount_path "$work" /work
        mount_path "$(realpath -- "$1")" "$source" readonly
        # The file may be readable only through one of this user's other groups.
        for group in $(id -G); do groups+=(--group-add "$group"); done
        [[ ! -d $model_store ]] || mount_path "$model_store" /models readonly
        [[ ! -d $engine_cache ]] || mount_path "$engine_cache" /engines
        local accepted=no program=()
        if ((published_runner)); then
            ! nvidia_accepted "$ROOT/.env" || accepted=yes
            program=(/app/nvidia_parts.py run python /app/upscale_frames.py)
            groups+=(-e "NVIDIA_LICENSE_ACCEPTED=$accepted" --entrypoint python)
        fi
        docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video \
            --network none --user "$(id -u):$(id -g)" "${groups[@]}" "${mounts[@]}" \
            "$(image_of "$model")" "${program[@]}" "${args[@]}" --input "$source" --output "/work/${2##*/}"
    fi
}

# add_streams <finished video> <source> <result> <note>: the source's audio, subtitles, fonts, chapters and tags beside the
# new picture. Nothing is encoded here except audio and subtitles that the container cannot hold.
add_streams() {
    local start tail=() fonts=()
    # ffmpeg would move each input to zero on its own, and so the sound against a picture that starts later.
    start=$(ffprobe -v error -show_entries format=start_time -of default=nw=1:nk=1 "$2")
    [[ $start =~ ^-?[0-9.]+$ ]] || start=0
    set_stream_args "$2"
    read -r -a tail <<< "$(container_args "$1")"
    [[ $container == mp4 ]] || fonts=(-map '1:t?' -c:t copy)
    ffmpeg -nostdin -v error -y -copyts -i "$1" -i "$2" -map 0:v:0 -map '1:a?' -map '1:s?' "${fonts[@]}" \
        -map_chapters 1 -map_metadata 1 -c:v copy "${stream_args[@]}" ${4:+-metadata:s:v:0 "handler_name=$4"} \
        -output_ts_offset "$(awk -v s="$start" 'BEGIN { print -s }')" "${tail[@]}" "$3"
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
    web_is_set_up || die "the web app is not set up: run ./setup-openupscale.sh --web"
    need docker
    cd "$ROOT"
    case $action in
        start)
            ! database_not_copied || die "the database is still in PostgreSQL 17: run scripts/migrate_pg17_to_18.sh"
            [[ -s $(secrets_dir)/db_password ]] || "$ROOT/scripts/make_secrets.sh"
            ! card_twice "$(app_cards)" || die "a card is named more than once in ${card_settings[*]} in .env"
            outside_media ENGINE_CACHE_DIR "$engine_cache"
            mkdir -p "$engine_cache"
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
    local in=$1 out=$2 w cut=() found source
    require_video "$in"
    if ((! force)) && is_big_enough "$in"; then
        echo "skip (${in##*/} has $(display_height "$in") lines already, --force upscales it anyway): $in"
        return 0
    fi
    check_source "$in"
    w=$(target_width "$in" "$height")
    note_odd_shape "$in" "$w"
    if ((dry_run)); then
        echo "plan: $in -> $out (${w}x${height}, model ${model})"
        return 0
    fi
    if [[ -e $out ]]; then
        report_existing "$in" "$out"
        return 0
    fi
    if [[ $runner_mode != local ]]; then
        need docker
        [[ -n $(image_of "$model") ]] \
            || die "$model is not in the image from Docker Hub: docs/licences.md says how to build one that has it"
        has_image "$(image_of "$model")" \
            || die "no $(image_of "$model") image: run ./setup-openupscale.sh (or scripts/build_runner.sh)"
    fi
    [[ $model != vsr* ]] || (($(display_height "$in") >= 360)) \
        || echo "note: NVIDIA advises at least 360 lines for $model" >&2
    [[ $model != seedvr2-* ]] \
        || echo "note: $model is very slow: hours for a few minutes of film. Try preview first" >&2
    # Global, so the EXIT trap can still see it.
    claim_output "$out"
    if ((! claimed)) || [[ -e $out ]]; then
        ((! claimed)) || rm -rf -- "$work"
        echo "skip (another run is making it): $out"
        return 0
    fi
    trap 'rm -rf -- "$work"' EXIT
    # An interrupted ffmpeg or engine can still exit 0, so stop here rather than publish its output.
    stop_on_signals

    found=$(resolve_motion "$in")
    motion_filter "${found% *}" "${found#* }" > /dev/null || die "unknown motion mode: ${found% *}"
    echo "motion: ${found% *}"

    # The runner reads the source itself, repairs motion and turns the picture. ffmpeg first makes a lossless file only
    # of what the runner cannot time or turn, and of a sample, whose sound must be cut with it.
    source=$in
    ((length == 0)) || cut=(-ss "$start" -t "$length")
    if ((${#cut[@]})) || clock_restarts "$in" || odd_turn "$in"; then
        source="$work/source.mkv"
        set_stream_args "$in" between
        check_space "$in" 1
        # ffmpeg also turns the picture here, and the file no longer says that it should be turned.
        ffmpeg -nostdin -v error -y -i "$in" -map 0:v:0 -map '0:a?' -map '0:s?' -map '0:t?' "${cut[@]}" \
            -c:v ffv1 "${stream_args[@]}" -c:t copy "$source"
    else
        check_space "$in" 0
    fi

    echo "upscaling ${in##*/} (${model}, ${w}x${height})"
    run_engine "$source" "$work/picture.mkv" "$w" "${found% *}" "${found#* }"
    note_codec "$work/picture.mkv"
    add_streams "$work/picture.mkv" "$source" "$work/final.$container" "$( ((blind)) || record "$in")"
    check_result "$source" "$work/final.$container" "$(motion_yield "${found% *}")"
    # The first look was hours ago. Without -n, mv would replace what somebody put there since.
    mv -n -- "$work/final.$container" "$out" || true
    [[ ! -e $work/final.$container ]] || die "$out appeared during the run and is kept; this result is not"
    rm -rf -- "$work"
    exec {lock}>&-
    trap - EXIT
    echo "done: $out"
}

cmd_upscale() {
    local input=$1 files=() names=() f i failed=0
    [[ -e $input ]] || die "no such file or folder: $input"
    check_output_dir "$input"
    if [[ -f $input ]]; then files=("$input"); else find_videos "$input"; fi
    ((${#files[@]})) || die "no video files in $input"
    name_results "$input"
    stop_on_signals
    for i in "${!files[@]}"; do
        f=${files[i]}
        ((dry_run)) || mkdir -p "$(dirname "$out_dir/${names[i]}")"
        upscale_isolated "$f" "$out_dir/${names[i]}"
        if ((isolated_status != 0)); then
            echo "failed: $f" >&2
            failed=$((failed + 1))
        fi
    done
    ((failed == 0)) || die "$failed of ${#files[@]} files failed"
}

# preview and compare are asked for one video, so there is nothing to go on with.
require_small() { # require_small <file>
    ((force)) || ! is_big_enough "$1" \
        || die "${1##*/} has $(display_height "$1") lines already: add --force, or a larger --height"
}

cmd_preview() {
    local input=$1 name out w middle
    [[ -f $input ]] || die "preview needs one video file"
    require_video "$input"
    check_output_dir "$input"
    require_small "$input"
    name=$(basename "$input")
    out="$out_dir/previews/${name%.*}.${height}p.$container"
    length=30
    place_excerpt "$input" "$length"
    if ((! dry_run)); then
        mkdir -p "$out_dir/previews"
        rm -f -- "$out"
    fi
    upscale_one "$input" "$out"
    ((dry_run)) && return 0
    # Left: plain resize. Right: OpenUpscale. Both from the middle of the sample.
    w=$(target_width "$input" "$height")
    middle=$(awk -v d="$(duration "$out")" 'BEGIN { print d / 2 }')
    ffmpeg -nostdin -v error -y -ss "$(awk -v s="$start" -v m="$middle" 'BEGIN { print s + m }')" -i "$input" \
        -ss "$middle" -i "$out" -filter_complex \
        "[0:v]scale=${w}:${height}:flags=bicubic,setsar=1[a];[a][1:v]hstack" \
        -frames:v 1 "${out%.*}.compare.png"
    [[ -s ${out%.*}.compare.png ]] || die "could not make the side-by-side picture of $out"
    echo "compare: ${out%.*}.compare.png"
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
            -o | --height | --gpu | --model | --models | --motion | --parity | --seconds | --quality | --start | \
                --aspect | --codec | --bits | --container | --audio | --clean | --name | --licence | --source)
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
                    --start) start=$2 start_given=1 ;;
                    --aspect) aspect=$2 ;;
                    --codec) codec=$2 ;;
                    --bits) bits=$2 ;;
                    --container) container=$2 ;;
                    --audio) audio=$2 ;;
                    --clean) check_clean "$2" ;;
                    --name) own_name=$2 ;;
                    --licence) own_licence=$2 ;;
                    --source) own_source=$2 ;;
                esac
                shift 2
                ;;
            --force)
                force=1
                shift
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
    start=$((10#$start)) # 08 is not an octal number
    [[ $aspect =~ ^(source|4:3|16:9)$ ]] || die "--aspect must be source, 4:3 or 16:9"
    check_output_options
    check_model "$model"
    # Absolute, since ffmpeg takes a relative "S01:Pilot.avi" for a protocol. A link keeps its own name.
    [[ -z $target ]] || target=$(realpath -ms -- "$target")
    out_dir=$(realpath -ms -- "$out_dir")
    # The numbers of nvidia-smi, also where the cards differ: CUDA's own order puts the fastest first.
    # https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/environment-variables.html
    [[ $command == doctor ]] || export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=$gpu

    case $command in
        doctor) cmd_doctor ;;
        encoders) need ffmpeg && cmd_encoders ;;
        add-model)
            [[ -n $target ]] || die "add-model needs a file (see ./openupscale.sh help add-model)"
            cmd_add_model "$target"
            ;;
        info | preview | upscale | compare)
            [[ -n $target ]] || die "$command needs a file (see ./openupscale.sh help $command)"
            need ffmpeg ffprobe
            "cmd_$command" "$target"
            ;;
        *) die "unknown command: $command (try help)" ;;
    esac
}

main "$@"
