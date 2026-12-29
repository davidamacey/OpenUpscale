#!/usr/bin/env bash
# The one settings file, .env, as the scripts read it. Sourced after ROOT is set. The environment goes first, as it
# does with Compose.

# env_value <name> [file]: read one setting without running the file, unquoting it as Compose does.
# Only scripts/make_secrets.sh asks for a secret.
env_value() {
    local value file=${2:-$ROOT/.env}
    [[ -f $file ]] || return 0
    value=$(sed -n "s/^$1=//p" "$file" | tail -n 1)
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

# from_root <path>: a relative folder is relative to the repository, as Compose reads it.
from_root() {
    if [[ $1 == /* ]]; then echo "$1"; else echo "$ROOT/${1#./}"; fi
}

# The web app is set up: .env holds more than what the command line alone writes.
web_is_set_up() {
    [[ -f $ROOT/.env ]] \
        && awk -F= '/^[A-Z_]+=/ && $1 !~ /^(MODEL_STORE_DIR|COMPOSE_FILE|IMAGE_TAG|NVIDIA_LICENSE_ACCEPTED)$/ { found = 1 }
            END { exit !found }' "$ROOT/.env"
}

# old_store: the model store that config.local, the second settings file of earlier versions, still names.
old_store() {
    local value
    [[ -f $ROOT/config.local ]] || return 0
    value=$(env_value MODEL_STORE_DIR "$ROOT/config.local")
    # Setup wrote it with the shell's own escapes.
    printf '%s\n' "${value//\\/}"
}

model_store=${MODEL_STORE_DIR:-$(env_value MODEL_STORE_DIR)}
if [[ -z $model_store && -n $(old_store) && ${SETUP_RUNS:-0} == 0 ]]; then
    echo "note: config.local is no longer read: ./setup-openupscale.sh moves its model store to .env" >&2
fi
model_store=$(from_root "${model_store:-weights}")

# Engines that TensorRT builds from the weights on first use.
engine_cache=${ENGINE_CACHE_DIR:-$(env_value ENGINE_CACHE_DIR)}
engine_cache=$(from_root "${engine_cache:-$model_store/engines}")

# What people upload in the web app.
upload_dir=${UPLOAD_DIR:-$(env_value UPLOAD_DIR)}
upload_dir=$(from_root "${upload_dir:-uploads}")
