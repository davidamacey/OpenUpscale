#!/usr/bin/env bash
# Build the web app's images and check that each one starts.
# Usage: scripts/build_images.sh [--check] [api|worker|frontend|runner|public-worker ...]   (default: the web app's three)
# "runner" is the model runner's two images, with SeedVR2 and without. "public-worker" is the worker for Docker Hub.
#   --check  build under a tag of its own that is removed again, and only what differs from the :local image. For the
#            merge gate and CI: the images that the running app uses stay as they are.
# BUILD_CACHE, such as type=gha, keeps the layers outside this machine:
# https://docs.docker.com/build/cache/backends/
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/env_file.sh
source "$ROOT/scripts/env_file.sh"
# shellcheck source=scripts/images.sh
source "$ROOT/scripts/images.sh"

die() {
    echo "error: $*" >&2
    exit 1
}

check=0 tag=local
if [[ ${1:-} == --check ]]; then
    check=1 tag=check
    shift
fi
images=("$@")
((${#images[@]})) || images=(api worker frontend)
command -v docker > /dev/null || die "Docker is not installed"

# The base of the worker: ours when it was built just now, else the one that is there.
seedvr_tag=${OPENUPSCALE_SEEDVR_IMAGE:-openupscale-seedvr:local}
made=()
remove_checked() {
    ((! check || ${#made[@]} == 0)) || docker image rm "${made[@]}" > /dev/null
}
trap remove_checked EXIT

build() { # build <image> <tag>
    local context file label cache=() args=()
    read -r context file <<< "$(image_recipe "$1")"
    label=$(image_inputs "$1")
    case $1 in
        worker)
            label+=.$(inputs_label "$seedvr_tag")
            args=(--build-arg "RUNNER_IMAGE=$seedvr_tag")
            ;;
        public-worker)
            label+=.$(inputs_label "openupscale-public-runner:$tag")
            args=(--build-arg "RUNNER_IMAGE=openupscale-public-runner:$tag")
            ;;
    esac
    [[ -z ${BUILD_CACHE:-} ]] \
        || cache=(--cache-from "$BUILD_CACHE,scope=$1" --cache-to "$BUILD_CACHE,scope=$1,mode=max")
    docker build --load --file "$ROOT/$file" --label "$INPUTS_LABEL=$label" "${args[@]}" "${cache[@]}" \
        --tag "$2" "$ROOT/$context"
}

# A build can succeed and leave out a module, or a setting the server refuses.
starts() { # starts <image> <tag>
    local run=(docker run --rm --network none --read-only --tmpfs /tmp)
    case $1 in
        runner | seedvr) "${run[@]}" "$2" --help > /dev/null ;;
        api) "${run[@]}" "$2" python -c "import app.main, app.worker.tasks" ;;
        public-runner) "${run[@]}" "$2" --help > /dev/null ;;
        worker | public-worker) "${run[@]}" "$2" python -c "import app.worker.tasks" ;;
        frontend) "${run[@]}" --add-host openupscale-api:127.0.0.1 "$2" nginx -t ;;
    esac
}

is_current() { # is_current <image>
    [[ $(inputs_label "openupscale-$1:local") == "$(expected_label "$1")" ]] || return 1
    [[ $1 != runner ]] || is_current seedvr
}

if [[ " ${images[*]} " == *" public-worker "* ]]; then images=(public-runner "${images[@]}"); fi
for image in "${images[@]}"; do
    [[ $image != seedvr ]] || image=runner
    image_recipe "$image" > /dev/null
    target=openupscale-$image:$tag
    if ((check)) && is_current "$image"; then
        echo "== $image: the :local image is built from these files"
        continue
    fi
    if ((check)) && [[ $image == runner && ! -d ${model_store:?}/wheels ]]; then
        # It would first download gigabytes, and into a worktree at that.
        echo "== runner: not checked, there are no wheels in $model_store"
        continue
    fi
    echo "== $image"
    if [[ $image == runner ]]; then
        if ((check)); then
            seedvr_tag=openupscale-seedvr:$tag
        else
            target=${OPENUPSCALE_RUNNER_IMAGE:-$target}
        fi
        OPENUPSCALE_RUNNER_IMAGE=$target OPENUPSCALE_SEEDVR_IMAGE=$seedvr_tag "$ROOT/scripts/build_runner.sh"
        made+=("$seedvr_tag")
        starts seedvr "$seedvr_tag" || die "$seedvr_tag was built and does not start"
    else
        build "$image" "$target"
    fi
    made+=("$target")
    starts "$image" "$target" || die "$target was built and does not start"
done
