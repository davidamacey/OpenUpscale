#!/usr/bin/env bash
# Install OpenUpscale: check the machine, then fetch what is missing. Safe to run again.
# Usage: ./setup-openupscale.sh [--web] [options]   (--help lists them)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"

usage() {
    cat << 'EOF'
./setup-openupscale.sh [--web] [options]      (also: ./openupscale.sh setup)

Installs what the command line needs; with --web, the web app too. Safe to run again: only what is missing is
downloaded. It asks when run in a terminal, and never needs a file edited by hand.

  --web              install the web app too (kept on reruns once set up)
  --cli              command line only
  --no-runner        video2x engine only: no span, x2plus, anime, general or vsr (saves about 4.8 GB)
  -y, --yes          never ask; needed to download from a script
  --dry-run          show what would be downloaded and written, change nothing
  --gpu N            GPU to check, and the one the web app uses (default 0, or OPENUPSCALE_GPU)
  --models-dir DIR   where model weights are kept (default: ./weights)

Web app (media folders are mounted read-only):
  --media DIR        look for tv, movies, home and pictures folders inside DIR
  --tv DIR  --movies DIR  --home DIR  --pictures DIR
  --port N           web page port (default 5480)

Without these, usual places are searched (OPENUPSCALE_MEDIA_ROOTS, colon separated, replaces them); a kind that
is not found gets an empty folder.
EOF
}

die() {
    echo "error: $*" >&2
    exit 1
}

web="" runner=1 yes=0 dry_run=0 gpu="" media_root="" models_dir="" port=""
declare -A given=()

while (($#)); do
    case $1 in
        --web) web=1 ;;
        --cli) web=0 ;;
        --no-runner) runner=0 ;;
        -y | --yes) yes=1 ;;
        --dry-run) dry_run=1 ;;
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
[[ -z $gpu || $gpu =~ ^[0-9]+$ ]] || die "--gpu must be a GPU number"
[[ -z $port || $port =~ ^[0-9]+$ ]] || die "--port must be a number"
[[ -z $media_root || -d $media_root ]] || die "--media is not a folder: $media_root"

interactive=0
[[ -t 0 ]] && ((! yes)) && interactive=1

if [[ -z $web ]]; then
    web=0
    if [[ -f $ROOT/.env ]]; then
        web=1
    elif ((${#given[@]})) || [[ -n $media_root || -n $port ]]; then
        web=1
    elif ((interactive)); then
        read -r -p "Also install the web app (browse, compare blind, queue)? [y/N] " answer
        [[ $answer == [yY]* ]] && web=1
    fi
fi
((! web || runner)) || die "the web app needs the model runner: drop --no-runner"

echo "Checking this machine"
check_tools
check_docker "$( ((web)) && echo web)"
check_gpu "${gpu:-${OPENUPSCALE_GPU:-0}}"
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

# find_media <kind>: the first usual folder of that kind, or nothing.
find_media() {
    local roots root name
    if [[ -n $media_root ]]; then
        roots=$media_root
    else
        roots=${OPENUPSCALE_MEDIA_ROOTS:-$HOME:/mnt/media:/mnt/*/media:/media:/srv/media}
    fi
    local IFS=:
    for root in $roots; do
        for name in $(tr ' ' ':' <<< "${names[$1]}"); do
            if [[ -d $root/$name ]]; then
                realpath -- "$root/$name"
                return 0
            fi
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
    local kind name found answer
    for kind in "${kinds[@]}"; do
        name=MEDIA_${kind^^}
        if [[ -n ${given[$kind]:-} ]]; then
            media[$kind]=${given[$kind]}
        elif [[ -f $ROOT/.env ]] && [[ -z $media_root ]] && ! unset_value "$name"; then
            continue
        else
            found=$(find_media "$kind")
            if ((interactive)); then
                read -r -p "Folder for $kind [${found:-none}]: " answer
                answer=${answer/#\~/$HOME}
                [[ -z $answer ]] || found=$answer
                [[ $found != none ]] || found=""
                [[ -z $found || -d $found ]] || die "not a folder: $found"
                [[ -z $found ]] || found=$(realpath -- "$found")
            fi
            # Compose needs all four: an unused one points at an empty folder.
            media[$kind]=${found:-$ROOT/results/no-media}
        fi
        echo "  $name = ${media[$kind]}"
    done
}

set_env() { # set_env <file> <name> <value>
    local escaped=${3//\\/\\\\}
    escaped=${escaped//&/\\&}
    escaped=${escaped//|/\\|}
    if grep -q "^$2=" "$1"; then
        sed -i "s|^$2=.*|$2=$escaped|" "$1"
    else
        printf '%s=%s\n' "$2" "$3" >> "$1"
    fi
}

write_env() {
    local file=$ROOT/.env kind
    if [[ ! -f $file ]]; then
        # Written aside first, so an interrupted run leaves no half-made settings.
        file=$ROOT/.env.new
        (umask 077 && cp "$ROOT/.env.example" "$file")
        set_env "$file" PUID "$(id -u)"
        set_env "$file" PGID "$(id -g)"
        set_env "$file" POSTGRES_PASSWORD "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
        set_env "$file" MODEL_STORE_DIR "$model_store"
        set_env "$file" WORKER_GPU "${gpu:-${OPENUPSCALE_GPU:-0}}"
    else
        [[ -z $gpu ]] || set_env "$file" WORKER_GPU "$gpu"
        [[ -z $models_dir ]] || set_env "$file" MODEL_STORE_DIR "$models_dir"
    fi
    for kind in "${!media[@]}"; do
        [[ ${media[$kind]} != "$ROOT/results/no-media" ]] || mkdir -p "${media[$kind]}"
        set_env "$file" "MEDIA_${kind^^}" "${media[$kind]}"
    done
    [[ -z $port ]] || set_env "$file" APP_PORT "$port"
    [[ $file == "$ROOT/.env" ]] || mv -- "$file" "$ROOT/.env"
}

# The web app's folders: all present, writable ones never inside a media folder.
check_folders() {
    local name folder real media_name source_dir store
    cd "$ROOT"
    for media_name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
        folder=$(env_value "$media_name")
        [[ $folder != "$ROOT/results/no-media" ]] || mkdir -p "$folder"
        [[ -d $folder ]] \
            || die "$media_name is not a folder: $folder (give it with --${media_name#MEDIA_}, in lower case)"
    done
    store=$(env_value MODEL_STORE_DIR)
    [[ -n $store ]] || die "MODEL_STORE_DIR is not set in .env: give --models-dir DIR"
    [[ $(realpath -m -- "$store") == $(realpath -m -- "$model_store") ]] \
        || die "config.local and .env name different model stores: give --models-dir DIR to set both"
    for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR; do
        folder=$(env_value "$name")
        [[ -n $folder ]] || die "$name is not set in .env"
        real=$(realpath -m -- "$folder")
        for media_name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
            source_dir=$(realpath -- "$(env_value "$media_name")")
            [[ $real/ != "$source_dir"/* ]] || die "$name must not be inside $media_name"
        done
        mkdir -p "$folder"
        [[ -w $folder ]] || die "$name is not writable: $folder"
    done
}

# A store named in .env by an earlier web setup is the command line's store too, unless config.local says so.
if [[ -n $models_dir ]]; then
    model_store=$models_dir
elif [[ -z ${MODEL_STORE_DIR:-} && -f $ROOT/.env ]]; then
    stored=$(env_value MODEL_STORE_DIR)
    if [[ -n $stored ]]; then
        model_store=$(cd "$ROOT" && realpath -m -- "$stored")
        [[ $model_store == "$ROOT/weights" ]] || models_dir=$model_store
    fi
fi

if ((web)); then
    echo "Media folders (read-only)"
    choose_media
fi

# --- what has to be downloaded -----------------------------------------------------------------

downloads=()
has_image "$IMAGE" || downloads+=("video2x engine: 1.9 GB download, 3 GB on disk")
if ((runner)); then
    has_image "$runner_image" || downloads+=("model runner image: 4.8 GB download, 8.5 GB on disk")
    find_missing_weights
    ((${#missing_weights[@]} == 0)) || downloads+=("model weights: 85 MB")
fi
if ((web)) && ! { has_image openupscale-api:local && has_image openupscale-worker:local \
    && has_image openupscale-frontend:local; }; then
    downloads+=("web app images: about 1 GB download, 2 GB on disk")
fi

if ((${#downloads[@]})); then
    echo "To download and build"
    printf '  %s\n' "${downloads[@]}"
    docker_root=$(docker info --format '{{.DockerRootDir}}' 2> /dev/null) || docker_root=""
    [[ ! -d $docker_root ]] || check_disk "Docker's storage" "$docker_root"
    check_disk "the model store" "$model_store"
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

if [[ -n $models_dir ]]; then
    touch "$ROOT/config.local"
    sed -i '/^MODEL_STORE_DIR=/d' "$ROOT/config.local"
    printf 'MODEL_STORE_DIR=%q\n' "$models_dir" >> "$ROOT/config.local"
fi
if ((web)); then
    write_env
    check_folders
fi

has_image "$IMAGE" || docker pull "$IMAGE"
docker run --rm --gpus "device=${gpu:-${OPENUPSCALE_GPU:-0}}" -e NVIDIA_DRIVER_CAPABILITIES=all "$IMAGE" \
    --list-devices || die "a container cannot use the GPU: check the NVIDIA Container Toolkit ($toolkit_url)"

if ((runner)); then
    MODEL_STORE_DIR="$model_store" "$ROOT/scripts/fetch_models.sh" core
    MODEL_STORE_DIR="$model_store" "$ROOT/scripts/build_runner.sh"
fi
if ((web)); then
    (cd "$ROOT" && docker compose build)
fi

echo
echo "Ready."
echo "  Try:     ./openupscale.sh preview <some video>"
if ((web)); then
    port=$(env_value APP_PORT)
    echo "  Web app: ./openupscale.sh start, then open http://127.0.0.1:${port:-5480}"
fi
echo "  Check:   ./openupscale.sh doctor"
