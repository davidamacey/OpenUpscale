#!/usr/bin/env bash
# process.sh — Upscale a single video episode via Docker.
#
# Usage:
#   ./scripts/process.sh INPUT_FILE [OPTIONS]
#
# Examples:
#   ./scripts/process.sh \
#       "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \
#       --preset balanced
#
#   ./scripts/process.sh \
#       "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \
#       --preset fast \
#       --target 4k
#
#   # Dry run (just probe, no processing)
#   ./scripts/process.sh VIDEO.avi --dry-run

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

INPUT_FILE="${1:-}"
if [ -z "$INPUT_FILE" ]; then
    echo "Usage: $0 INPUT_FILE [OPTIONS]"
    echo "       $0 --help"
    exit 1
fi
shift  # remaining args passed through to process.py

# Resolve to absolute path
INPUT_FILE="$(realpath "$INPUT_FILE")"

# Default output dir
OUTPUT_DIR="${OUTPUT_DIR:-/output/$(basename "$(dirname "$INPUT_FILE")")}"
mkdir -p "$OUTPUT_DIR"

echo "Processing: $INPUT_FILE"
echo "Output:     $OUTPUT_DIR"
echo

cd "$PROJECT_ROOT"

docker compose run --rm \
    -e OUTPUT_DIR=/output \
    upscaler \
    python3 /app/process.py \
        --input "$INPUT_FILE" \
        --output-dir /output \
        "$@"
