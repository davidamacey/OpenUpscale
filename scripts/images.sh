#!/usr/bin/env bash
# What our images are built from. Sourced after ROOT is set. Each image carries a label with a checksum of its
# inputs, so that one that a failed or forgotten build left behind can be told from the current one.

INPUTS_LABEL=org.openupscale.inputs

# The two public images are the worker for Docker Hub and what it is built on (docs/licences.md).
# image_recipe <runner|api|worker|frontend|public-runner|public-worker>: "<context> <Dockerfile>", as in docker-compose.yml.
image_recipe() {
    case $1 in
        runner) echo "runner runner/Dockerfile" ;;
        api) echo ". backend/Dockerfile" ;;
        worker | public-worker) echo ". backend/worker.Dockerfile" ;;
        public-runner) echo "runner runner/public.Dockerfile" ;;
        frontend) echo "frontend frontend/Dockerfile" ;;
        *) echo "error: no image is called $1" >&2 && return 1 ;;
    esac
}

# image_sources <image>: the files and folders that its build can see.
image_sources() {
    local context file words
    read -r context file <<< "$(image_recipe "$1")"
    if [[ $context != . ]]; then
        echo "$context"
        # The runner's images take the photo package from outside their folder.
        [[ $context != runner ]] || echo photos
        return
    fi
    printf '%s\n' "$file" "$file.dockerignore"
    while read -r -a words; do
        [[ ${words[0]:-} != COPY || ${words[1]} == --from=* ]] || printf '%s\n' "${words[@]:1:${#words[@]}-2}"
    done < "$ROOT/$file" | grep -v '^--'
}

files_checksum() { # files_checksum <file or folder below ROOT>...
    # What no build sees or keeps is left out. A source that is missing is for the build to complain about.
    (cd "$ROOT" && { find "$@" \( -name __pycache__ -o -name node_modules -o -name .svelte-kit -o -path frontend/build \
        -o -name '.env*' \) -prune -o -type f -print0 2> /dev/null || true; } \
        | LC_ALL=C sort -zu | xargs -0r sha256sum | sha256sum | cut -c1-16)
}

# image_inputs <image>: the checksum of everything it is built from, but not what its base image is built from.
image_inputs() {
    local sources
    mapfile -t sources < <(image_sources "$1")
    files_checksum "${sources[@]}"
}

# inputs_label <tag>: the checksum an image was built from, or nothing.
inputs_label() {
    docker image inspect "$1" --format "{{index .Config.Labels \"$INPUTS_LABEL\"}}" 2> /dev/null || true
}

# expected_label <image>: what its label says when it, and the runner images below the worker, are current.
expected_label() {
    case $1 in
        worker) echo "$(image_inputs worker).$(image_inputs runner)" ;;
        public-worker) echo "$(image_inputs public-worker).$(image_inputs public-runner)" ;;
        *) image_inputs "$1" ;;
    esac
}
