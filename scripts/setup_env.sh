#!/usr/bin/env bash
# setup_env.sh — Build the Docker image and download Phase 1 models.
# Run this once after cloning the repository.
#
# Usage:
#   ./scripts/setup_env.sh [--skip-build] [--skip-models]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

SKIP_BUILD=false
SKIP_MODELS=false

for arg in "$@"; do
    case $arg in
        --skip-build)  SKIP_BUILD=true ;;
        --skip-models) SKIP_MODELS=true ;;
    esac
done

echo "============================================"
echo "  Video Upscaler — Environment Setup"
echo "============================================"
echo "Project root: $PROJECT_ROOT"
echo

cd "$PROJECT_ROOT"

# ── Prerequisites ─────────────────────────────────────────────────────────
echo "[1/4] Checking prerequisites..."
command -v docker >/dev/null 2>&1 || { echo "ERROR: docker not found"; exit 1; }
command -v nvidia-smi >/dev/null 2>&1 || { echo "WARNING: nvidia-smi not found — GPU may not be available"; }

nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null \
    && echo "GPU detected" || echo "WARNING: Could not query GPU"

# ── Docker build ──────────────────────────────────────────────────────────
if [ "$SKIP_BUILD" = false ]; then
    echo
    echo "[2/4] Building Docker image..."
    docker compose build upscaler
    echo "Image built: davidamacey/video-upscaler:latest"
else
    echo "[2/4] Skipping Docker build (--skip-build)"
fi

# ── Create directories ────────────────────────────────────────────────────
echo
echo "[3/4] Creating local directories..."
mkdir -p weights logs temp
echo "  weights/ — model weights cache"
echo "  logs/    — processing logs"
echo "  temp/    — temporary frame storage"

# ── Download models ───────────────────────────────────────────────────────
if [ "$SKIP_MODELS" = false ]; then
    echo
    echo "[4/4] Downloading Phase 1 models..."
    docker compose run --rm download-models
else
    echo "[4/4] Skipping model download (--skip-models)"
fi

# ── Verify setup ──────────────────────────────────────────────────────────
echo
echo "============================================"
echo "  Running setup verification..."
echo "============================================"
docker compose run --rm verify

echo
echo "============================================"
echo "  Setup complete!"
echo
echo "  Next steps:"
echo "  1. Test a single episode:"
echo "     ./scripts/process.sh \\"
echo '       "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \\'
echo "       --preset fast"
echo
echo "  2. Process all Sample Programme episodes:"
echo "     ./scripts/batch.sh --preset balanced"
echo "============================================"
