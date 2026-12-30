#!/usr/bin/env bash
# What OpenUpscale is made of, and checks that it is all there. Sourced by openupscale.sh and
# setup-openupscale.sh, which set ROOT first. Each failed check prints what to do about it.

# shellcheck source=scripts/env_file.sh
source "$ROOT/scripts/env_file.sh"
manifest=${MODEL_MANIFEST:-$ROOT/models/manifest.tsv}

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

# secrets_dir [file]: the folder of the secret files; a relative one is relative to the repository.
secrets_dir() {
    local folder
    folder=$(env_value SECRETS_DIR "${1:-$ROOT/.env}")
    from_root "${folder:-secrets}"
}

# Whether other machines can open the web app, and nothing asks them who they are.
open_without_signin() {
    local bind
    bind=$(env_value APP_BIND)
    [[ ${bind:-127.0.0.1} != 127.* && ! -s $(secrets_dir)/household_passphrase_argon2 ]]
}

# The volumes of the web app's database: PostgreSQL 17 before, 18 now.
OLD_VOLUME=openupscale_postgres_data
NEW_VOLUME=openupscale_postgres18_data
has_volume() { docker volume inspect "$1" > /dev/null 2>&1; }
# Starting now would show an empty app while the data waits in the old volume.
database_not_copied() {
    [[ -z $(env_value DB_DATA_DIR) ]] || return 1 # the data is in the operator's own folder
    has_volume "$OLD_VOLUME" && ! has_volume "$NEW_VOLUME"
}

# web_image <api|worker|frontend> [file]: the image that Compose uses. They come from Docker Hub when
# docker-compose.prod.yml is in COMPOSE_FILE.
web_image() {
    local tag file=${2:-$ROOT/.env}
    if uses_published "$file"; then
        tag=$(env_value IMAGE_TAG "$file")
        echo "davidamacey/openupscale-$1:${tag:-latest}"
    else
        echo "openupscale-$1:local"
    fi
}
uses_published() { [[ :$(env_value COMPOSE_FILE "$1"): == *:docker-compose.prod.yml:* ]]; }

# choose_runner <file>: sets runner_image, the image of the command line. It is built by scripts/build_runner.sh, and the
# web app's worker is made from it. With the images from Docker Hub the worker does the work of both.
choose_runner() {
    runner_image=openupscale-runner:local published_runner=0
    if uses_published "$1"; then
        runner_image=$(web_image worker "$1") published_runner=1
    fi
    runner_image=${OPENUPSCALE_RUNNER_IMAGE:-$runner_image}
}
choose_runner "$ROOT/.env"

# nvidia_accepted <file>: NVIDIA's terms for the parts of the image from Docker Hub that are off without them
# (docs/licences.md).
nvidia_accepted() { [[ ${NVIDIA_LICENSE_ACCEPTED:-$(env_value NVIDIA_LICENSE_ACCEPTED "$1")} == yes ]]; }

has_image() { docker image inspect "$1" > /dev/null 2>&1; }

check_images() {
    command -v docker > /dev/null && docker info > /dev/null 2>&1 || return 0
    if has_image "$runner_image"; then
        ok "model runner image ($runner_image)"
    else
        bad "the model runner image is missing" "./setup-openupscale.sh"
    fi
    if ((published_runner)); then
        if ! nvidia_accepted "$ROOT/.env"; then
            warn "NVIDIA's parts are off: vsr does not run and other models are slower" \
                "read docs/licences.md, then ./setup-openupscale.sh --accept-nvidia-license"
        else
            ok "NVIDIA's terms are accepted: TensorRT, NPP and nvidia-vfx are on"
        fi
    fi
    [[ ! -d $engine_cache || -w $engine_cache ]] \
        || warn "cannot write to $engine_cache: the models run in PyTorch, which is slower" "make the folder yours"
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

# The web app's workers, one for each card (docker-compose.yml).
card_settings=(WORKER_GPU WORKER_GPU_2 WORKER_GPU_3)

# app_cards: the cards of the web app as in .env, like 0,2.
app_cards() {
    local name number found=()
    for name in "${card_settings[@]}"; do
        number=$(env_value "$name")
        [[ ! $number =~ ^[0-9]+$ ]] || found+=("$number")
    done
    local IFS=,
    echo "${found[*]}"
}

# card_twice <list>: true when a card is in it more than once. Two workers would crowd it.
card_twice() { [[ -n $(tr ',' '\n' <<< "$1" | sort | uniq -d) ]]; }

# list_gpus: every card with its free memory, also left in gpu_free by number.
list_gpus() {
    local cards index name free total
    declare -gA gpu_free=()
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
        gpu_free[$index]=$free
        ok "GPU $index:${name}, $free of $total MiB free"
    done <<< "$cards"
}

# check_gpus <list>: after list_gpus, the chosen cards like 0,2 must exist.
check_gpus() {
    local index chosen
    ((${#gpu_free[@]})) || return 0
    ! card_twice "$1" || bad "a GPU is chosen more than once: $1" "name each card once in ${card_settings[*]} in .env"
    IFS=, read -r -a chosen <<< "$1"
    for index in "${chosen[@]}"; do
        if [[ -z ${gpu_free[$index]:-} ]]; then
            bad "there is no GPU $index" "pick one of the numbers above with --gpu N or OPENUPSCALE_GPU"
        elif [[ ${gpu_free[$index]} =~ ^[0-9]+$ ]] && ((gpu_free[$index] < 4000)); then
            warn "GPU $index has only ${gpu_free[$index]} MiB free" "stop other GPU jobs, or pick a card with --gpu N"
        fi
    done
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
            if ffmpeg -nostdin -v error -f lavfi -i color=size=256x256:duration=0.1 -c:v av1_nvenc -f null - \
                > /dev/null 2>&1; then
                ok "the card encodes AV1"
            else
                ok "the card has no AV1 encoder (RTX 40 and newer have one): --codec av1 writes HEVC on it"
            fi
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

# weight_groups <settings file> <web: 0 or 1>: sets weight_groups to the models this installation is to have. The web app's
# AI grade has its own, unless it is switched off. Never photo-trial: those are for the owner's comparison only.
weight_groups() {
    weight_groups=(core photo)
    (($2)) && [[ $(env_value AI_GRADE "$1") != off ]] || return 0
    weight_groups+=(grading)
    [[ $(env_value AI_GRADE_FACES "$1") != on ]] || weight_groups+=(grading-faces)
}

# find_missing_weights: after weight_groups. Sets missing_weights to the files that are not in the model store, and
# missing_bytes to their size.
find_missing_weights() {
    local name group file rest bytes
    missing_weights=() missing_bytes=0
    while IFS=$'\t' read -r name group file rest; do
        [[ $name != \#* && " ${weight_groups[*]} " == *" $group "* ]] || continue
        [[ -f $model_store/$file ]] && continue
        missing_weights+=("$file")
        bytes=${rest##*$'\t'}
        [[ ! $bytes =~ ^[0-9]+$ ]] || missing_bytes=$((missing_bytes + bytes))
    done < "$manifest"
}

check_weights() {
    local name group file sum rest wrong=() web=0
    ! web_is_set_up || web=1
    weight_groups "$ROOT/.env" "$web"
    find_missing_weights
    while IFS=$'\t' read -r name group file sum rest; do
        [[ $name != \#* && " ${weight_groups[*]} " == *" $group "* && -f $model_store/$file ]] || continue
        echo "$sum  $model_store/$file" | sha256sum --check --status 2> /dev/null || wrong+=("$file")
    done < "$manifest"
    if ((${#wrong[@]})); then
        bad "damaged model weights in $model_store: ${wrong[*]}" \
            "delete them, then scripts/fetch_models.sh ${weight_groups[*]}"
    elif ((${#missing_weights[@]})); then
        warn "missing model weights in $model_store: ${missing_weights[*]}" "scripts/fetch_models.sh ${weight_groups[*]}"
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
