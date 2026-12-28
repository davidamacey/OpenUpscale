#!/usr/bin/env bash
# Install OpenUpscale: check the machine, then fetch what is missing. Safe to run again.
# Usage: ./setup-openupscale.sh [--web] [options]   (--help lists them)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SETUP_RUNS=1
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"

usage() {
    cat << 'EOF'
./setup-openupscale.sh [--web] [options]      (also: ./openupscale.sh setup)

Installs what the command line needs; with --web, the web app too. Safe to run again: only what is missing is
downloaded. It asks when run in a terminal, and never needs a file edited by hand.

  --web              install the web app too (kept on reruns once set up)
  --cli              command line only
  -y, --yes          never ask; needed to download from a script
  --rebuild          build the images again, after updating OpenUpscale
  --published        take the images from Docker Hub and build nothing; installs the web app, and stays so on reruns.
                     They leave out SeedVR2 and some parts of NVIDIA's, see the next option
  --accept-nvidia-license
                     accept NVIDIA's terms (docs/licences.md) and download those parts from NVIDIA: 5 GB. Without them
                     vsr does not run and other models are slower. --yes alone does not accept them
  --dry-run          show what would be downloaded and written, change nothing
  --gpu N[,N,N]      GPU to check, and the one the web app uses (default 0, or OPENUPSCALE_GPU). The web app can
                     use up to three, like 0,2: each makes a video of its own at the same time
  --models-dir DIR   where model weights are kept (default: ./weights)

Web app (media folders are mounted read-only):
  --media DIR        look for tv, movies, home and pictures folders inside DIR
  --tv DIR  --movies DIR  --home DIR  --pictures DIR
  --port N           web page port (default 5480)

Without these, usual places are searched (OPENUPSCALE_MEDIA_ROOTS, colon separated, replaces them); a kind that
is not found stays unused.
EOF
}

die() {
    echo "error: $*" >&2
    exit 1
}

web="" yes=0 dry_run=0 rebuild=0 published=0 accept_nvidia=0 gpu="" media_root="" models_dir="" port=""
declare -A given=()

while (($#)); do
    case $1 in
        --web) web=1 ;;
        --cli) web=0 ;;
        -y | --yes) yes=1 ;;
        --dry-run) dry_run=1 ;;
        --rebuild) rebuild=1 ;;
        --published) published=1 ;;
        --accept-nvidia-license) accept_nvidia=1 ;;
        -h | --help) usage && exit 0 ;;
        --gpu | --models-dir | --media | --tv | --movies | --home | --pictures | --port)
            (($# >= 2)) || die "$1 needs a value"
            case $1 in
                --gpu) gpu=$2 ;;
                --models-dir) models_dir=$(realpath -m -- "$2") ;;
                --media) media_root=$2 ;;
                --port) port=$2 ;;
                *)
                    [[ -d $2 ]] || die "$1 is not a folder: $2"
                    given[${1#--}]=$(realpath -- "$2")
                    ;;
            esac
            shift
            ;;
        *) die "unknown option: $1 (see ./setup-openupscale.sh --help)" ;;
    esac
    shift
done
# valid_cards <list>: one to three numbers, like 0,2.
valid_cards() { [[ $1 =~ ^[0-9]+(,[0-9]+){0,2}$ ]] && ! card_twice "$1"; }
cards_rule="must be a GPU number, or up to three different ones like 0,2"
[[ -z $gpu ]] || valid_cards "$gpu" || die "--gpu $cards_rule"
[[ -z $port ]] || { [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && ((port <= 65535)); } \
    || die "--port must be a number from 1 to 65535"
[[ -z $media_root || -d $media_root ]] || die "--media is not a folder: $media_root"

interactive=0
[[ -t 0 ]] && ((! yes)) && interactive=1

if [[ -z $web ]]; then
    web=0
    if web_is_set_up; then
        web=1
    elif ((${#given[@]} || published)) || [[ -n $media_root || -n $port ]]; then
        web=1
    elif ((interactive)); then
        read -r -p "Also install the web app (browse, compare blind, queue)? [y/N] " answer
        [[ $answer == [yY]* ]] && web=1
    fi
fi

# The cards asked for, else those the web app already uses.
gpu_flag=$gpu
if [[ -z $gpu ]]; then
    ((! web)) || gpu=$(app_cards)
    [[ -n $gpu ]] || gpu=${OPENUPSCALE_GPU:-0}
fi

echo "Checking this machine"
check_tools
check_docker "$( ((web)) && echo web)"
list_gpus
if ((web && interactive && ${#gpu_free[@]} > 1)) && [[ -z $gpu_flag ]] && ! web_is_set_up; then
    read -r -p "Which cards may the web app use? One, or several like 0,2 [$gpu]: " answer
    [[ -z $answer ]] || gpu=${answer// /}
    valid_cards "$gpu" || die "this $cards_rule"
fi
((! web)) || echo "      WORKER_GPU = $gpu"
check_gpus "$gpu"
check_nvenc
((problems == 0)) || die "fix the FAIL lines above, then run this again"

# --- media folders and settings of the web app -------------------------------------------------

kinds=(tv movies home pictures)
declare -A names=(
    [tv]="tv tv_shows shows series TV"
    [movies]="movies films Movies"
    [home]="home home-videos Videos"
    [pictures]="pictures photos Pictures"
)
declare -A media=()

# usual_folders <kind>: every usual folder of that kind, or those under --media.
usual_folders() {
    local roots root name
    if [[ -n $media_root ]]; then
        roots=$media_root
    else
        roots=${OPENUPSCALE_MEDIA_ROOTS:-$HOME:/mnt/media:/mnt/*/media:/media:/srv/media}
    fi
    local IFS=:
    for root in $roots; do
        for name in $(tr ' ' ':' <<< "${names[$1]}"); do
            [[ ! -d $root/$name ]] || realpath -- "$root/$name"
        done
    done
}

# A setting that is absent or still the example's placeholder.
unset_value() {
    local value
    value=$(env_value "$1")
    [[ -z $value || $value == /path/to/* ]]
}

choose_media() {
    local kind name found answer configured
    for kind in "${kinds[@]}"; do
        name=MEDIA_${kind^^}
        configured=""
        unset_value "$name" || configured=$(env_value "$name")
        if [[ -n ${given[$kind]:-} ]]; then
            media[$kind]=${given[$kind]}
        else
            found=$(usual_folders "$kind" | sed -n 1p)
            # A configured folder stays unless --media finds one of its kind.
            [[ -z $configured || (-n $media_root && -n $found) ]] || continue
            if ((interactive)); then
                read -r -p "Folder for $kind [${found:-none}]: " answer
                answer=${answer/#\~/$HOME}
                [[ -z $answer ]] || found=$answer
                [[ $found != none ]] || found=""
                [[ -z $found || -d $found ]] || die "not a folder: $found"
                [[ -z $found ]] || found=$(realpath -- "$found")
            fi
            # An unused one stays empty, and Compose mounts an empty folder for it.
            media[$kind]=$found
        fi
        echo "  $name = ${media[$kind]:-not used}"
    done
}

# end_line <file>: add the final newline it may lack, so that what is appended stays on its own line.
end_line() {
    [[ -z $(tail -c 1 "$1") ]] || echo >> "$1"
}

set_env() { # set_env <file> <name> <value>
    local escaped=${3//\\/\\\\}
    escaped=${escaped//&/\\&}
    escaped=${escaped//|/\\|}
    if grep -q "^$2=" "$1"; then
        sed -i "s|^$2=.*|$2=$escaped|" "$1"
    else
        end_line "$1"
        printf '%s=%s\n' "$2" "$3" >> "$1"
    fi
}

set_cards() { # set_cards <file> <list>
    local index chosen
    IFS=, read -r -a chosen <<< "$2"
    for index in "${!card_settings[@]}"; do
        set_env "$1" "${card_settings[$index]}" "${chosen[$index]:-}"
    done
}

# The settings as they will be, written aside: .env changes only when everything has worked.
draft_env() {
    local kind files
    draft=$(mktemp "$ROOT/.env.new.XXXXXX") # mode 600
    if web_is_set_up; then
        cat "$ROOT/.env" > "$draft"
        [[ -z $gpu_flag ]] || set_cards "$draft" "$gpu_flag"
        [[ -z $models_dir && -n $(env_value MODEL_STORE_DIR "$draft") ]] \
            || set_env "$draft" MODEL_STORE_DIR "$model_store"
    else
        cat "$ROOT/.env.example" > "$draft"
        set_env "$draft" PUID "$(id -u)"
        set_env "$draft" PGID "$(id -g)"
        set_env "$draft" MODEL_STORE_DIR "$model_store"
        set_cards "$draft" "$gpu"
    fi
    for kind in "${!media[@]}"; do
        set_env "$draft" "MEDIA_${kind^^}" "${media[$kind]}"
    done
    [[ -z $port ]] || set_env "$draft" APP_PORT "$port"
    if ((published)) && ! uses_published "$draft"; then
        files=$(env_value COMPOSE_FILE "$draft")
        set_env "$draft" COMPOSE_FILE "${files:-docker-compose.yml}:docker-compose.prod.yml"
    fi
    # The images of the files here, also after an update.
    ! uses_published "$draft" || set_env "$draft" IMAGE_TAG "$(< "$ROOT/VERSION")"
    ((! accept_nvidia)) || set_env "$draft" NVIDIA_LICENSE_ACCEPTED yes
    choose_runner "$draft"
    # Known only now that the model store is.
    engine_cache=${ENGINE_CACHE_DIR:-$(env_value ENGINE_CACHE_DIR "$draft")}
    engine_cache=$(from_root "${engine_cache:-$model_store/engines}")
}

# Asked once, and never taken from --yes.
ask_nvidia() {
    local answer
    ((published_runner)) && ! nvidia_accepted "$draft" || return 0
    echo "NVIDIA's TensorRT, NPP and nvidia-vfx are not in the images. NVIDIA's terms: docs/licences.md"
    echo "Without them the vsr models do not run and the others are slower."
    answer=n
    ((! interactive)) || read -r -p "Accept NVIDIA's terms, and download them from NVIDIA (5 GB)? [y/N] " answer
    if [[ $answer == [yY]* ]]; then
        set_env "$draft" NVIDIA_LICENSE_ACCEPTED yes
    else
        echo "  left out. Later: ./setup-openupscale.sh --accept-nvidia-license"
    fi
}

# inside <path> <folder>
inside() {
    [[ $(realpath -m -- "$1")/ == "$(realpath -m -- "$2")"/* ]]
}

# The draft's folders: media present, writable ones outside them. Changes nothing.
check_folders() {
    local name folder media_name source_dir parent
    cd "$ROOT"
    for media_name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
        folder=$(env_value "$media_name" "$draft")
        name=${media_name#MEDIA_}
        [[ -z $folder || -d $folder ]] \
            || die "$media_name is not a folder: $folder (give it with --${name,,})"
    done
    [[ $(realpath -m -- "$(env_value MODEL_STORE_DIR "$draft")") == "$(realpath -m -- "$model_store")" ]] \
        || die "MODEL_STORE_DIR is another folder in your shell than in .env: give --models-dir DIR to choose"
    for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR ENGINE_CACHE_DIR; do
        folder=$(env_value "$name" "$draft")
        # By default the engines are in the model store.
        [[ -n $folder || $name != ENGINE_CACHE_DIR ]] || continue
        [[ -n $folder ]] || die "$name is not set in .env"
        for media_name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
            source_dir=$(env_value "$media_name" "$draft")
            [[ -z $source_dir ]] || ! inside "$folder" "$source_dir" || die "$name must not be inside $media_name"
        done
        parent=$(realpath -m -- "$folder")
        while [[ ! -e $parent ]]; do parent=$(dirname "$parent"); done
        [[ -d $parent && -w $parent ]] || die "$name is not writable: $folder"
    done
}

make_folders() {
    local name
    cd "$ROOT"
    for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR; do
        mkdir -p "$(env_value "$name" "$draft")"
    done
}

# The model store is never written inside a media folder, whether or not the web app is installed.
check_store() {
    local kind folder root name folders=()
    for kind in "${kinds[@]}"; do
        folders+=("${given[$kind]:-}")
        folders+=("$(env_value "MEDIA_${kind^^}")")
        while read -r folder; do folders+=("$folder"); done < <(usual_folders "$kind")
    done
    for folder in "${folders[@]}"; do
        [[ -n $folder && -d $folder ]] || continue
        ! inside "$model_store" "$folder" || die "the model store is inside a media folder: $folder"
    done
}

# One store for the command line and the web app: the option, the environment, .env, or the file that earlier
# versions kept it in.
old=$(old_store)
if [[ -n $models_dir ]]; then
    model_store=$models_dir
elif [[ -z ${MODEL_STORE_DIR:-} ]]; then
    stored=$(env_value MODEL_STORE_DIR)
    [[ -z $stored || -z $old || $(from_root "$stored") == "$(from_root "$old")" ]] \
        || die "config.local and .env name different model stores: give --models-dir DIR to choose"
    if [[ -n $old && -z $stored ]]; then models_dir=$(from_root "$old") && model_store=$models_dir; fi
fi
# The web app's check names the setting; the command line has no draft to check.
((web)) || check_store

draft=""
# A run that stops part way leaves .env as it was.
undo() {
    [[ -z $draft ]] || rm -f -- "$draft"
}
trap undo EXIT

if ((web)); then
    echo "Media folders (read-only)"
    choose_media
    draft_env
    ask_nvidia
    check_folders
fi

# --- what has to be downloaded -----------------------------------------------------------------

build_runner=0 build_web=0
downloads=()
if ((! published_runner)) && ! { has_image "$runner_image" && has_image "$seedvr_image"; }; then
    build_runner=1
    downloads+=("model runner images: 12 GB download, 21 GB on disk, with NVIDIA's CUDA, TensorRT and VFX libraries"
        "  under NVIDIA's terms, which you accept by going on (docs/licences.md)")
fi
find_missing_weights
((${#missing_weights[@]} == 0)) || downloads+=("model weights: 150 MB")
web_images=()
if ((web)); then
    for name in api worker frontend; do web_images+=("$(web_image "$name" "$draft")"); done
fi
if ((web)) && ! { has_image "${web_images[0]}" && has_image "${web_images[1]}" && has_image "${web_images[2]}"; }; then
    build_web=1
    if ((published_runner)); then
        downloads+=("images from Docker Hub: about 5 GB download, 9 GB on disk, with NVIDIA's CUDA libraries"
            "  under NVIDIA's terms, which you accept by going on (docs/licences.md)")
    else
        downloads+=("web app images: about 1 GB download, 2 GB on disk")
    fi
fi
fetch_nvidia=0
if ((published_runner)) && nvidia_accepted "$draft" && ! has_nvidia_parts; then
    fetch_nvidia=1
    downloads+=("NVIDIA's TensorRT, NPP and nvidia-vfx, from NVIDIA: 5 GB download, 5 GB on disk")
fi
if ((rebuild)); then
    build_runner=$((! published_runner)) build_web=$web
    downloads+=("rebuild of the images: downloads what changed")
fi

if ((${#downloads[@]})); then
    echo "To download and build"
    printf '  %s\n' "${downloads[@]}"
    docker_root=$(docker info --format '{{.DockerRootDir}}' 2> /dev/null) || docker_root=""
    [[ ! -d $docker_root ]] || check_disk "Docker's storage" "$docker_root"
    check_disk "the model store" "$model_store"
    ((problems == 0)) || die "fix the FAIL lines above, then run this again"
else
    echo "Nothing to download."
fi

if ((dry_run)); then
    echo "Dry run: nothing changed."
    exit 0
fi
if ((${#downloads[@]} && ! yes)); then
    ((interactive)) || die "not a terminal: run again with --yes to download"
    read -r -p "Continue? [Y/n] " answer
    [[ $answer != [nN]* ]] || die "stopped; nothing was downloaded"
fi

# --- install -----------------------------------------------------------------------------------

if ((web)); then
    make_folders
    # Also moves the secrets that an earlier version kept in .env.
    "$ROOT/scripts/make_secrets.sh" "$draft"
fi

MODEL_STORE_DIR="$model_store" "$ROOT/scripts/fetch_models.sh" core
((! build_runner)) || MODEL_STORE_DIR="$model_store" "$ROOT/scripts/build_runner.sh"
if ((build_web && published_runner)); then
    for name in "${web_images[@]}"; do
        docker pull "$name" || die "cannot get $name from Docker Hub: run setup again without --published to build it"
    done
elif ((build_web)); then
    "$ROOT/scripts/build_images.sh"
fi
# nvidia-smi is put into the container by the NVIDIA Container Toolkit.
IFS=, read -r -a chosen <<< "$gpu"
for card in "${chosen[@]}"; do
    docker run --rm --gpus "device=$card" --entrypoint nvidia-smi "$runner_image" -L \
        || die "a container cannot use GPU $card: check the NVIDIA Container Toolkit ($toolkit_url)"
done
if ((fetch_nvidia)); then
    # The worker does this too when it starts; here one sees it, and the command line needs no network later.
    mkdir -p "$engine_cache"
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e NVIDIA_LICENSE_ACCEPTED=yes \
        --mount "type=bind,\"src=${engine_cache//\"/\"\"}\",dst=/engines" \
        --entrypoint python "$runner_image" /app/nvidia_parts.py start true
    has_nvidia_parts || echo "note: without NVIDIA's parts for now; the worker tries again when it starts" >&2
fi

# Everything worked: keep the settings.
if ((! web)) && [[ -n $models_dir ]]; then
    draft=$(mktemp "$ROOT/.env.new.XXXXXX")
    [[ ! -f $ROOT/.env ]] || cat "$ROOT/.env" > "$draft"
    set_env "$draft" MODEL_STORE_DIR "$models_dir"
fi
if [[ -n $draft ]]; then
    mv -- "$draft" "$ROOT/.env"
    draft=""
fi
if [[ -n $old ]]; then
    sed -i '/^MODEL_STORE_DIR=/d' "$ROOT/config.local"
    if [[ -s $ROOT/config.local ]]; then
        echo "note: nothing reads config.local any more; its model store is now in .env"
    else
        rm -f -- "$ROOT/config.local"
    fi
fi

echo
echo "Ready."
echo "  Try:     ./openupscale.sh preview <some video>"
if ((web)); then
    port=$(env_value APP_PORT)
    ! database_not_copied || echo "  First:   scripts/migrate_pg17_to_18.sh copies your database to PostgreSQL 18"
    echo "  Web app: ./openupscale.sh start, then open http://127.0.0.1:${port:-5480}"
fi
echo "  Check:   ./openupscale.sh doctor"
