#!/usr/bin/env bash
# Build the model runner image from the base image and the wheels in the model store.
# Usage: scripts/build_runner.sh   (fetches any missing wheel first)
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
given_store=${MODEL_STORE_DIR:-}
# shellcheck source=/dev/null
[[ -f $root/config.local ]] && source "$root/config.local"
store=${given_store:-${MODEL_STORE_DIR:-$root/weights}}
base=$(sed -n 's/^ARG BASE=//p' "$root/runner/Dockerfile")
tag=${OPENUPSCALE_RUNNER_IMAGE:-openupscale-runner:local}

command -v docker > /dev/null || { echo "error: Docker is not installed" >&2 && exit 1; }
mkdir -p "$store/wheels"
# pip skips files it already has, so this downloads nothing when the wheels are complete.
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$store/wheels:/wheels" -v "$root/runner/requirements.txt:/requirements.txt:ro" "$base" \
    pip download --no-deps --only-binary=:all: --dest /wheels --extra-index-url https://pypi.nvidia.com \
    -r /requirements.txt
DOCKER_BUILDKIT=1 docker build --build-context "wheels=$store/wheels" -t "$tag" "$root/runner"
echo "built $tag"
