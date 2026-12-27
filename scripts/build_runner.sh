#!/usr/bin/env bash
# Build the model runner's two images from the base image and the wheels in the model store: one with every model
# but SeedVR2, and on top of it one with SeedVR2 too, which the web app's worker is made from.
# Usage: scripts/build_runner.sh   (fetches any missing wheel first)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
# shellcheck source=scripts/images.sh
source "$ROOT/scripts/images.sh"
store=$model_store
base=$(sed -n 's/^ARG BASE=//p' "$ROOT/runner/Dockerfile")

command -v docker > /dev/null || { echo "error: Docker is not installed" >&2 && exit 1; }

fetch() { # fetch <folder> <requirements> <index>
    mkdir -p "$store/$1"
    # pip skips files it already has, so this downloads nothing when the wheels are complete.
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
        -v "$store/$1:/wheels" -v "$ROOT/runner/$2:/requirements.txt:ro" "$base" \
        pip download --no-deps --only-binary=:all: --dest /wheels --extra-index-url "$3" -r /requirements.txt
}

export DOCKER_BUILDKIT=1
# Both are built from the one folder.
label="$INPUTS_LABEL=$(image_inputs runner)"
fetch wheels requirements.txt https://pypi.nvidia.com
docker build --build-context "wheels=$store/wheels" --label "$label" -t "${runner_image:?}" "$ROOT/runner"
echo "built $runner_image"
fetch wheels-seedvr seedvr-requirements.txt https://download.pytorch.org/whl/cu134
docker build --build-context "wheels=$store/wheels-seedvr" --build-arg "RUNNER_IMAGE=$runner_image" \
    -f "$ROOT/runner/seedvr.Dockerfile" --label "$label" -t "${seedvr_image:?}" "$ROOT/runner"
echo "built $seedvr_image"
