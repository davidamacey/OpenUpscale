#!/usr/bin/env bash
# Run tests/gpu inside the runner image, with this checkout's code. Needs Docker, an NVIDIA GPU and .venv (pytest).
# Usage: scripts/gpu_tests.sh [gpu number] [pytest options]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/checks.sh
source "$ROOT/scripts/checks.sh"
gpu=${1:-0}
(($#)) && shift
venv=$(realpath "$ROOT/.venv")
mkdir -p "$engine_cache"
accepted=no
! nvidia_accepted "$ROOT/.env" || accepted=yes
# pytest comes from .venv, after the image's own packages, so that its PyAV and numpy are the ones tested.
exec docker run --rm --gpus "device=$gpu" -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video --network none \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    -v "$ROOT:/repo:ro" -v "$venv:/venv:ro" -v "$model_store:/models:ro" -v "$engine_cache:/engines" -w /repo \
    -e "NVIDIA_LICENSE_ACCEPTED=$accepted" --entrypoint python "${runner_image:?}" \
    runner/nvidia_parts.py run python -c '
import sys
sys.path.append("/venv/lib/python3.12/site-packages")
import pytest
sys.exit(pytest.main(["-p", "no:cacheprovider", "tests/gpu", *sys.argv[1:]]))' "$@"
