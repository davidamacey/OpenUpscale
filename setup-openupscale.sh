#!/usr/bin/env bash
# Prepare a fresh machine: checks, .env, folders, model weights and images. Safe to run again.
# Usage: ./setup-openupscale.sh
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"

die() {
    echo "error: $*" >&2
    exit 1
}

# env_value <name>: read one setting from .env without running the file.
env_value() {
    sed -n "s/^$1=//p" .env | tail -n 1
}

set_env() { # set_env <name> <value>
    local escaped=${2//\\/\\\\}
    escaped=${escaped//&/\\&}
    sed -i "s|^$1=.*|$1=${escaped//|/\\|}|" .env
}

for tool in docker ffmpeg curl nvidia-smi sha256sum realpath; do
    command -v "$tool" > /dev/null || die "$tool is not installed"
done
docker compose version > /dev/null 2>&1 || die "Docker Compose v2 is not installed"
grep -q nvidia <<< "$(docker info --format '{{json .Runtimes}}')" \
    || die "Docker has no NVIDIA runtime: install the NVIDIA Container Toolkit"
nvidia-smi --query-gpu=index,name,memory.total --format=csv

# The command-line tool's model store, if one is already configured, is reused.
configured_store=""
if [[ -f config.local ]]; then
    # shellcheck source=/dev/null
    configured_store=$(source config.local && echo "${MODEL_STORE_DIR:-}")
fi

if [[ ! -f .env ]]; then
    cp .env.example .env
    chmod 600 .env
    set_env PUID "$(id -u)"
    set_env PGID "$(id -g)"
    set_env POSTGRES_PASSWORD "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
    [[ -z $configured_store ]] || set_env MODEL_STORE_DIR "$configured_store"
    echo "Created .env. Set the MEDIA_ folders in it, then run this again."
    exit 0
fi

for name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
    folder=$(env_value "$name")
    [[ -d $folder ]] || die "$name in .env is not a folder: $folder"
done

store=$(env_value MODEL_STORE_DIR)
[[ -n $store ]] || die "MODEL_STORE_DIR is not set in .env"
[[ -z $configured_store || $(realpath -m -- "$store") == $(realpath -m -- "$configured_store") ]] \
    || die "config.local and .env name different model stores: make them agree"

for name in OUTPUT_DIR WORK_DIR MODEL_STORE_DIR; do
    folder=$(env_value "$name")
    [[ -n $folder ]] || die "$name is not set in .env"
    real=$(realpath -m -- "$folder")
    for media in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
        source_dir=$(realpath -- "$(env_value "$media")")
        [[ $real/ != "$source_dir"/* ]] || die "$name must not be inside $media"
    done
    mkdir -p "$folder"
    [[ -w $folder ]] || die "$name is not writable: $folder"
done

# The weights, then the runner image the worker is built on, then the app images.
MODEL_STORE_DIR="$store" scripts/fetch_models.sh core
MODEL_STORE_DIR="$store" scripts/build_runner.sh
docker compose build

echo "Ready. Start with: ./openupscale.sh start  (or: docker compose up -d)"
echo "Then open http://127.0.0.1:$(env_value APP_PORT)"
