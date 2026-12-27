#!/usr/bin/env bash
# Build the model runner image from the base image and the wheels in the model store.
# Usage: scripts/build_runner.sh   (fetches any missing wheel first)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/env_file.sh
source "$ROOT/scripts/env_file.sh"
# shellcheck source=scripts/images.sh
source "$ROOT/scripts/images.sh"
store=$model_store
base=$(sed -n 's/^ARG BASE=//p' "$ROOT/runner/Dockerfile")
tag=${OPENUPSCALE_RUNNER_IMAGE:-openupscale-runner:local}

command -v docker > /dev/null || { echo "error: Docker is not installed" >&2 && exit 1; }
mkdir -p "$store/wheels"
# pip skips files it already has, so this downloads nothing when the wheels are complete.
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$store/wheels:/wheels" -v "$ROOT/runner/requirements.txt:/requirements.txt:ro" "$base" \
    pip download --no-deps --only-binary=:all: --dest /wheels --extra-index-url https://pypi.nvidia.com \
    -r /requirements.txt
DOCKER_BUILDKIT=1 docker build --build-context "wheels=$store/wheels" \
    --label "$INPUTS_LABEL=$(image_inputs runner)" -t "$tag" "$ROOT/runner"
echo "built $tag"
