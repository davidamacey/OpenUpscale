#!/usr/bin/env bash
# What OpenUpscale is made of, and checks that it is all there. Sourced by openupscale.sh and
# setup-openupscale.sh, which set ROOT first. Each failed check prints what to do about it.

IMAGE="ghcr.io/k4yt3x/video2x@sha256:e21b6893269b4cb6f5603802726fd7537be241f6b39217b73530478861acbca1"
# Local paths (model store) live in config.local, which git ignores. The environment goes first.
given_store=${MODEL_STORE_DIR:-}
# shellcheck source=/dev/null
[[ -f $ROOT/config.local ]] && source "$ROOT/config.local"
MODEL_STORE_DIR=${given_store:-${MODEL_STORE_DIR:-}}
model_store=${MODEL_STORE_DIR:-$ROOT/weights}
manifest=${MODEL_MANIFEST:-$ROOT/models/manifest.tsv}
# Built by scripts/build_runner.sh; runs the models that video2x does not ship.
runner_image=${OPENUPSCALE_RUNNER_IMAGE:-openupscale-runner:local}

toolkit_url="https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html"
problems=0
warnings=0

ok() { echo "ok    $1"; }

# warn|bad <what is wrong> <how to fix it>
warn() {
    printf 'WARN  %s\n      fix: %s\n' "$1" "$2"
    warnings=$((warnings + 1))
}

bad() {
    printf 'FAIL  %s\n      fix: %s\n' "$1" "$2"
    problems=$((problems + 1))
}

# env_value <name> [file]: read one setting of the web app without running the file, unquoting it as
# Compose does. Only scripts/make_secrets.sh asks for a secret.
env_value() {
    local value
    value=$(sed -n "s/^$1=//p" "${2:-$ROOT/.env}" | tail -n 1)
    value=${value%$'\r'}
    case $value in
        \"*) value=${value#\"} && value=${value%%\"*} ;;
        \'*) value=${value#\'} && value=${value%%\'*} ;;
        *)
            value=${value%%[[:space:]]#*}
            value=${value%"${value##*[![:space:]]}"}
            ;;
    esac
    printf '%s\n' "$value"
}

# secrets_dir [file]: the folder of the secret files; a relative one is relative to the repository.
secrets_dir() {
    local folder=""
    [[ ! -f ${1:-$ROOT/.env} ]] || folder=$(env_value SECRETS_DIR "${1:-$ROOT/.env}")
    folder=${folder:-./secrets}
    [[ $folder == /* ]] || folder="$ROOT/${folder#./}"
    printf '%s\n' "$folder"
}

# The volumes of the web app's database: PostgreSQL 17 before, 18 now.
OLD_VOLUME=openupscale_postgres_data
NEW_VOLUME=openupscale_postgres18_data
has_volume() { docker volume inspect "$1" > /dev/null 2>&1; }
# Starting now would show an empty app while the data waits in the old volume.
database_not_copied() { has_volume "$OLD_VOLUME" && ! has_volume "$NEW_VOLUME"; }

has_image() { docker image inspect "$1" > /dev/null 2>&1; }

check_images() {
    command -v docker > /dev/null && docker info > /dev/null 2>&1 || return 0
    if has_image "$IMAGE"; then
        ok "video2x engine image (the default model)"
    else
        bad "the video2x engine image is missing" "./setup-openupscale.sh"
    fi
    if has_image "$runner_image"; then
        ok "model runner image ($runner_image)"
    else
        warn "no model runner image: span, x2plus, anime, general and vsr cannot run" "./setup-openupscale.sh"
    fi
}

check_tools() {
    local tool package
    for tool in ffmpeg ffprobe curl sha256sum realpath; do
        case $tool in
            ffprobe) package=ffmpeg ;;
            sha256sum | realpath) package=coreutils ;;
            *) package=$tool ;;
        esac
        if command -v "$tool" > /dev/null; then
            ok "$tool is installed"
        else
            bad "$tool is not installed" "sudo apt install $package (or your distribution's package)"
        fi
    done
}

# check_docker [web]: with "web", Docker Compose too.
check_docker() {
    local answer
    if ! command -v docker > /dev/null; then
        bad "Docker is not installed" "https://docs.docker.com/engine/install/"
        return 0
    fi
    if ! answer=$(docker info --format '{{json .Runtimes}}' 2>&1); then
        if [[ $answer == *"permission denied"* ]]; then
            bad "this user may not use Docker" "sudo usermod -aG docker \$USER, then log out and in"
        else
            bad "the Docker daemon does not answer" "sudo systemctl start docker"
        fi
        return 0
    fi
    ok "Docker is running"
    if [[ $answer == *nvidia* ]]; then
        ok "Docker has the NVIDIA runtime"
    else
        bad "Docker has no NVIDIA runtime" \
            "install the NVIDIA Container Toolkit, then sudo nvidia-ctk runtime configure --runtime=docker \
and restart Docker: $toolkit_url"
    fi
    [[ ${1:-} == web ]] || return 0
    if docker compose version > /dev/null 2>&1; then
        ok "Docker Compose v2 is installed"
    else
        bad "Docker Compose v2 is not installed" "sudo apt install docker-compose-plugin"
    fi
}

# check_gpu <number>: every card with its free memory; the chosen one must exist.
check_gpu() {
    local cards index name free total found=0
    if ! command -v nvidia-smi > /dev/null; then
        bad "no NVIDIA driver (nvidia-smi is missing)" "install the NVIDIA driver, then reboot"
        return 0
    fi
    if ! cards=$(nvidia-smi --query-gpu=index,name,memory.free,memory.total --format=csv,noheader,nounits 2> /dev/null) \
        || [[ -z $cards ]]; then
        bad "nvidia-smi finds no working GPU" "run nvidia-smi to see why; a driver update often needs a reboot"
        return 0
    fi
    while IFS=, read -r index name free total; do
        index=${index// /} free=${free// /} total=${total// /}
        ok "GPU $index:${name}, $free of $total MiB free"
        [[ $index == "$1" ]] || continue
        found=1
        [[ $free =~ ^[0-9]+$ ]] && ((free < 4000)) \
            && warn "GPU $index has only $free MiB free" "stop other GPU jobs, or pick a card with --gpu N"
    done <<< "$cards"
    ((found)) || bad "there is no GPU $1" "pick one of the numbers above with --gpu N or OPENUPSCALE_GPU"
}

# The encoder of the finished file. A listed NVENC that does not work would fail every upscale.
check_nvenc() {
    command -v ffmpeg > /dev/null || return 0
    local encoders
    encoders=$(ffmpeg -hide_banner -encoders 2> /dev/null) || encoders=""
    if [[ ${OPENUPSCALE_ENCODER:-} != x265 && $encoders == *hevc_nvenc* ]]; then
        if ffmpeg -nostdin -v error -f lavfi -i color=size=256x256:duration=0.1 -c:v hevc_nvenc -f null - \
            > /dev/null 2>&1; then
            ok "ffmpeg encodes with NVENC"
        else
            bad "ffmpeg lists NVENC but cannot use it" \
                "update the NVIDIA driver, or export OPENUPSCALE_ENCODER=x265 (slower)"
        fi
    elif [[ $encoders == *libx265* ]]; then
        warn "ffmpeg encodes with x265 on the CPU, which is slow" "use an ffmpeg built with NVENC"
    else
        bad "ffmpeg has no HEVC encoder (NVENC or x265)" "install your distribution's full ffmpeg package"
    fi
}

# Sets missing_weights to the core files that are not in the model store.
find_missing_weights() {
    local name group file rest
    missing_weights=()
    while IFS=$'\t' read -r name group file rest; do
        [[ $name != \#* && $group == core ]] || continue
        [[ -f $model_store/$file ]] || missing_weights+=("$file")
    done < "$manifest"
}

check_weights() {
    local name group file sum rest wrong=()
    find_missing_weights
    while IFS=$'\t' read -r name group file sum rest; do
        [[ $name != \#* && $group == core && -f $model_store/$file ]] || continue
        echo "$sum  $model_store/$file" | sha256sum --check --status 2> /dev/null || wrong+=("$file")
    done < "$manifest"
    if ((${#wrong[@]})); then
        bad "damaged model weights in $model_store: ${wrong[*]}" \
            "delete them, then scripts/fetch_models.sh"
    elif ((${#missing_weights[@]})); then
        warn "missing model weights in $model_store: ${missing_weights[*]}" "scripts/fetch_models.sh"
    else
        ok "model weights are complete in $model_store"
    fi
}

# free_gb <path>: space left where the path is, or will be.
free_gb() {
    local path=$1
    while [[ ! -e $path ]]; do path=$(dirname "$path"); done
    df -Pk "$path" 2> /dev/null | awk 'NR == 2 { printf "%d\n", $4 / 1048576 }'
}

# check_disk <what> <path>
check_disk() {
    local free
    free=$(free_gb "$2") || return 0
    [[ -n $free ]] || return 0
    if ((free < 2)); then
        bad "$1 has $free GB free ($2)" "free some space"
    elif ((free < 20)); then
        warn "$1 has only $free GB free ($2)" "free some space; long videos need many GB while they run"
    else
        ok "$1 has $free GB free ($2)"
    fi
}
