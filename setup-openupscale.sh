#!/usr/bin/env bash
# Install or update OpenUpscale: check the machine, then fetch what is missing. Safe to run again.
#
#   curl -fsSL https://raw.githubusercontent.com/davidamacey/OpenUpscale/main/setup-openupscale.sh | bash
#
# In a clone: ./setup-openupscale.sh [options]   (--help lists them)
set -euo pipefail

# Piped into bash, or a copy of this file on its own: fetch the few files that run a release into ./openupscale, and
# run the setup among them. Models, settings and videos there are kept, so running it again updates.
bootstrap() {
    local dir=${OPENUPSCALE_DIR:-openupscale} at_end=(--start) yes=0 dry=0 options=() version=""
    local stall=(--connect-timeout 20 --speed-limit 1000 --speed-time "${OPENUPSCALE_STALL_SECONDS:-60}")
    # For a mirror, or a test: where the VERSION file and the archives of the tags are.
    local raw=${OPENUPSCALE_RAW_URL:-https://raw.githubusercontent.com/davidamacey/OpenUpscale/main}
    local archives=${OPENUPSCALE_ARCHIVE_URL:-https://github.com/davidamacey/OpenUpscale/archive/refs/tags}
    while (($#)); do
        case $1 in
            --dir)
                (($# >= 2)) || { echo "error: --dir needs a value" >&2 && exit 1; }
                dir=$2
                shift
                ;;
            --version)
                (($# >= 2)) || { echo "error: --version needs a value" >&2 && exit 1; }
                version=$2
                shift
                ;;
            --no-start) at_end=() ;;
            --dry-run) dry=1 at_end=() options+=("$1") ;;
            -y | --yes) yes=1 options+=("$1") ;;
            *) options+=("$1") ;;
        esac
        shift
    done

    local tool
    for tool in curl tar; do
        command -v "$tool" > /dev/null || { echo "error: $tool is not installed" >&2 && exit 1; }
    done
    if [[ -e $dir/.git ]]; then
        echo "error: $dir is a git checkout: run ./setup-openupscale.sh in it, or give --dir" >&2
        exit 1
    fi
    # The questions are asked at the terminal, since this script may be coming through stdin.
    local answers=/dev/null
    if ((! yes && ! dry)); then
        if ! { : < /dev/tty; } 2> /dev/null; then
            echo "error: no terminal to ask in: add --yes, such as  curl ... | bash -s -- --yes" >&2
            echo "  and --accept-nvidia-license to use NVIDIA's parts (docs/licences.md)" >&2
            exit 1
        fi
        answers=/dev/tty
    fi

    scratch=$(mktemp -d)
    trap 'rm -rf -- "$scratch"' EXIT
    mkdir "$scratch/files"
    [[ -n $version ]] || version=$(curl -fsSL --retry 3 "${stall[@]}" "$raw/VERSION") || version=""
    [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
        || { echo "error: could not download $raw/VERSION" >&2 && exit 1; }
    echo "Downloading OpenUpscale $version"
    curl -fsSL --retry 3 "${stall[@]}" -o "$scratch/release.tar.gz" "$archives/v$version.tar.gz" \
        || { echo "error: could not download $archives/v$version.tar.gz" >&2 && exit 1; }
    # Only what runs the published images. The first part of each path is the archive's own folder.
    tar -xzf "$scratch/release.tar.gz" -C "$scratch/files" --strip-components=1 \
        --wildcards --no-wildcards-match-slash \
        '*/openupscale.sh' '*/setup-openupscale.sh' '*/VERSION' '*/.env.example' '*/LICENSE' '*/NOTICE' \
        '*/docs/licences.md' '*/docker-compose.yml' '*/docker-compose.prod.yml' '*/docker/no-media/.gitkeep' \
        '*/models/*.tsv' '*/scripts/*.sh' '*/runner/*.py' \
        || { echo "error: version $version is not a release of OpenUpscale" >&2 && exit 1; }
    # Releases before 0.3.0 have no photos/, and this script, which comes from main, installs them too.
    tar -xzf "$scratch/release.tar.gz" -C "$scratch/files" --strip-components=1 \
        --wildcards --no-wildcards-match-slash '*/photos/*.py' 2> /dev/null || true

    # A dry run leaves nothing behind.
    ((! dry)) || dir=$scratch/files
    mkdir -p "$dir"
    [[ $dir == "$scratch/files" ]] || cp -a "$scratch/files/." "$dir/"
    cd "$dir"
    ((dry)) || echo "Installed in $PWD"
    ./setup-openupscale.sh --published "${at_end[@]}" "${options[@]}" < "$answers"
}

# A download that stops part way runs nothing: this is the first thing that does.
if [[ -z ${BASH_SOURCE[0]:-} || ! -f $(dirname -- "${BASH_SOURCE[0]}")/scripts/checks.sh ]]; then
    bootstrap "$@"
    exit 0
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SETUP_RUNS=1
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"

usage() {
    cat << 'EOF'
./setup-openupscale.sh [options]      (also: ./openupscale.sh setup)

Installs the web app and the command line from the images on Docker Hub, with every model. Safe to run again: only what
is missing is downloaded, and an installation keeps how it was set up. It asks when run in a terminal, and never needs a
file edited by hand.

  --cli              command line only
  --web              the web app too, where only the command line was installed
  -y, --yes          never ask; needed to download from a script
  --rebuild          build the images again, after updating OpenUpscale
  --start, --no-start  start the web app at the end, or do not (without either, it asks)
  --published        take the images from Docker Hub (the default of a new installation)
  --build            build the images on this machine instead, for work on the code
  --accept-nvidia-license
                     accept NVIDIA's terms for TensorRT, NPP and nvidia-vfx (docs/licences.md), which are in the
                     images from Docker Hub. Without that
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

web="" yes=0 dry_run=0 rebuild=0 published=0 build=0 start="" accept_nvidia=0 gpu="" media_root="" models_dir="" port=""
declare -A given=()

while (($#)); do
    case $1 in
        --web) web=1 ;;
        --cli) web=0 ;;
        -y | --yes) yes=1 ;;
        --dry-run) dry_run=1 ;;
        --rebuild) rebuild=1 ;;
        --published) published=1 ;;
        --build) build=1 ;;
        --start) start=1 ;;
        --no-start) start=0 ;;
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
((! build || ! published)) || die "--build and --published: give one"
[[ -z $gpu ]] || valid_cards "$gpu" || die "--gpu $cards_rule"
[[ -z $port ]] || { [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && ((port <= 65535)); } \
    || die "--port must be a number from 1 to 65535"
[[ -z $media_root || -d $media_root ]] || die "--media is not a folder: $media_root"

interactive=0
[[ -t 0 ]] && ((! yes)) && interactive=1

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

# An installation of the command line alone, from before: it takes the images from Docker Hub, or it has built the
# runner and has its weights.
command_line_only() {
    ! web_is_set_up || return 1
    # Setup notes in .env how it was installed; before 0.2.0 it did not.
    [[ -z $(env_value COMPOSE_FILE) ]] || return 0
    weight_groups "$ROOT/.env" 0
    find_missing_weights
    ((${#missing_weights[@]} == 0)) && has_image openupscale-runner:local
}

if [[ -z $web ]]; then
    web=1
    if ((! ${#given[@]})) && [[ -z $media_root$port ]] && command_line_only; then web=0; fi
fi
# An update keeps to how it was installed, and a new installation takes the published images.
if ((build)); then
    published=0
elif ((! published)); then
    if web_is_set_up || command_line_only; then
        # What it has.
        ! uses_published "$ROOT/.env" || published=1
    else
        published=1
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
        elif [[ -z $configured && -z $media_root ]] && ((! interactive)) && web_is_set_up; then
            # An update that cannot ask adds no folder: an unused one may have been left out on purpose.
            media[$kind]=""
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
    if ((! web)); then
        [[ ! -f $ROOT/.env ]] || cat "$ROOT/.env" > "$draft"
        [[ -z $models_dir ]] || set_env "$draft" MODEL_STORE_DIR "$models_dir"
        [[ -n $(env_value COMPOSE_FILE "$draft") ]] || set_env "$draft" COMPOSE_FILE docker-compose.yml
    elif web_is_set_up; then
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
    files=$(env_value COMPOSE_FILE "$draft")
    if ((published)) && ! uses_published "$draft"; then
        set_env "$draft" COMPOSE_FILE "${files:-docker-compose.yml}:docker-compose.prod.yml"
    elif ((! published)) && uses_published "$draft"; then
        files=":$files:"
        files=${files//:docker-compose.prod.yml:/:}
        files=${files#:}
        set_env "$draft" COMPOSE_FILE "${files%:}"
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
    echo "The worker image holds NVIDIA's TensorRT, NPP and nvidia-vfx, under NVIDIA's terms: docs/licences.md"
    echo "They stay off until you accept those terms: then the vsr models do not run and the others are slower."
    answer=n
    ((! interactive)) || read -r -p "Accept NVIDIA's terms, and turn these parts on? [y/N] " answer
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
    local name folder media_name source_dir parent results
    cd "$ROOT"
    for media_name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
        folder=$(env_value "$media_name" "$draft")
        name=${media_name#MEDIA_}
        [[ -z $folder || -d $folder ]] \
            || die "$media_name is not a folder: $folder (give it with --${name,,})"
    done
    [[ $(realpath -m -- "$(env_value MODEL_STORE_DIR "$draft")") == "$(realpath -m -- "$model_store")" ]] \
        || die "MODEL_STORE_DIR is another folder in your shell than in .env: give --models-dir DIR to choose"
    for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR ENGINE_CACHE_DIR UPLOAD_DIR; do
        folder=$(env_value "$name" "$draft")
        # Settings from before there were uploads do not name it.
        [[ $name != UPLOAD_DIR ]] || folder=${folder:-uploads}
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
    # Uploads are deleted some time after their last use.
    results=$(env_value OUTPUT_DIR "$draft")
    ! inside "$folder" "$results" && ! inside "$results" "$folder" \
        || die "UPLOAD_DIR and OUTPUT_DIR must not be inside each other: $results"
}

make_folders() {
    local name
    cd "$ROOT"
    for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR; do
        mkdir -p "$(env_value "$name" "$draft")"
    done
    name=$(env_value UPLOAD_DIR "$draft")
    mkdir -p "${name:-uploads}"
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
fi
draft_env
ask_nvidia
((! web)) || check_folders

# --- what has to be downloaded -----------------------------------------------------------------

build_runner=0 build_web=0
downloads=()
if ((! published_runner)) && ! has_image "$runner_image"; then
    build_runner=1
    downloads+=("model runner image: 9 GB download, 16 GB on disk, with NVIDIA's CUDA, TensorRT and VFX libraries"
        "  under NVIDIA's terms, which you accept by going on (docs/licences.md)")
fi
weight_groups "$draft" "$web"
find_missing_weights
((${#missing_weights[@]} == 0)) || downloads+=("model weights: $(((missing_bytes + 500000) / 1000000)) MB")
web_images=() wanted=()
if ((web)); then
    wanted=(api worker frontend)
elif ((published_runner)); then
    wanted=(worker)
fi
for name in "${wanted[@]}"; do web_images+=("$(web_image "$name" "$draft")"); done
for name in "${web_images[@]}"; do has_image "$name" || build_web=1; done
if ((build_web)); then
    if ((published_runner)); then
        downloads+=("images from Docker Hub: about 7 GB download, 13 GB on disk, with NVIDIA's CUDA libraries"
            "  under NVIDIA's terms, which you accept by going on (docs/licences.md)")
    else
        downloads+=("web app images: about 1 GB download, 2 GB on disk")
    fi
fi
if ((rebuild)); then
    build_runner=$((! published_runner)) build_web=$((web || published_runner))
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

# Starting a new version changes the database, and the old one cannot read it after: save it while it is there.
if ((web)) && web_is_set_up \
    && grep -qx postgres <<< "$(cd "$ROOT" && docker compose ps --status running --services 2> /dev/null)"; then
    "$ROOT/scripts/backup.sh" || die "the database could not be saved, so nothing was updated"
    echo "To go back to the version before: https://davidamacey.github.io/OpenUpscale/getting-started/install#going-back"
fi

if ((web)); then
    make_folders
    # Also moves the secrets that an earlier version kept in .env.
    "$ROOT/scripts/make_secrets.sh" "$draft"
fi

MODEL_STORE_DIR="$model_store" "$ROOT/scripts/fetch_models.sh" "${weight_groups[@]}"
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
# Everything worked: keep the settings.
mv -- "$draft" "$ROOT/.env"
draft=""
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
if ((web)); then
    port=$(env_value APP_PORT)
    port=${port:-5480}
    if database_not_copied; then
        echo "  First:   scripts/migrate_pg17_to_18.sh copies your database to PostgreSQL 18"
    elif [[ -z $start ]] && ((interactive)); then
        read -r -p "Start the web app now? [Y/n] " answer
        [[ $answer == [nN]* ]] || start=1
    fi
    if [[ $start == 1 ]] && ! database_not_copied; then
        "$ROOT/openupscale.sh" start
        echo "  Web app: running, open http://127.0.0.1:$port"
    else
        echo "  Web app: cd $ROOT && ./openupscale.sh start, then open http://127.0.0.1:$port"
    fi
    if open_without_signin; then
        echo "  Note:    everybody on your network can use the web app, upload files to this machine and download"
        echo "           results. To ask for a passphrase: scripts/set_passphrase.sh. No uploads: UPLOADS=off in .env"
    fi
fi
echo "  Try:     cd $ROOT && ./openupscale.sh preview <some video>"
echo "  Check:   ./openupscale.sh doctor"
