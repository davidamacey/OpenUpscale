#!/usr/bin/env bash
# batch.sh — Batch-process a TV show directory via Docker.
#
# Usage:
#   ./scripts/batch.sh [OPTIONS]
#
# Examples:
#   # Process Sample Programme with balanced quality
#   ./scripts/batch.sh \
#       --show-dir "/media/tv/Sample Programme" \
#       --output-dir /output/sample_programme \
#       --preset balanced
#
#   # Resume interrupted batch
#   ./scripts/batch.sh \
#       --show-dir "/media/tv/Sample Programme" \
#       --output-dir /output/sample_programme \
#       --resume
#
#   # Check status without processing
#   ./scripts/batch.sh \
#       --show-dir "/media/tv/Sample Programme" \
#       --output-dir /output/sample_programme \
#       --status
#
#   # Quick test: process only first 2 episodes
#   ./scripts/batch.sh \
#       --show-dir "/media/tv/Sample Programme" \
#       --output-dir /output/sample_programme_test \
#       --preset fast \
#       --limit 2

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

# Defaults
SHOW_DIR="${SHOW_DIR:-/media/tv/Sample Programme}"
OUTPUT_DIR="${OUTPUT_DIR:-/output/sample_programme}"
SHOW_CONFIG="${SHOW_CONFIG:-configs/shows/sample_programme.yaml}"

cd "$PROJECT_ROOT"
mkdir -p "$OUTPUT_DIR"

echo "============================================"
echo "  Video Upscaler — Batch Processing"
echo "============================================"
echo "Show:   $SHOW_DIR"
echo "Output: $OUTPUT_DIR"
echo

# Pass all CLI args directly to batch_process.py
docker compose run --rm \
    upscaler \
    python3 /app/batch_process.py \
        --show-dir "/media/tv/Sample Programme" \
        --output-dir /output \
        --config /app/configs/shows/sample_programme.yaml \
        "$@"
