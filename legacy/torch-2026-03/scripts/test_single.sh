#!/usr/bin/env bash
# test_single.sh — Quick Video2X test: S7E18 "Episode Title" (162.8 MB, 22.2 min)
#
# Runs the full two-stage pipeline on one episode:
#   1. Video2X 2x Real-ESRGAN upscale (640x480 → 1280x960)
#   2. ffmpeg scale to 1920x1080 (4:3 pillarbox)
#
# Usage:
#   bash scripts/test_single.sh [--help-only]
#     --help-only   Print Video2X --help and exit (useful for verifying CLI flags)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "${SCRIPT_DIR}")"

VIDEO2X_IMAGE="ghcr.io/k4yt3x/video2x:6.4.0"

INPUT_FILE="/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi"
OUTPUT_DIR="${PROJECT_DIR}/output/Sample Programme/Season 7"
OUTPUT_FILE="${OUTPUT_DIR}/S07E18 - Episode Title.mkv"
TEMP_FILE="${OUTPUT_DIR}/.tmp_S07E18 - Episode Title.mkv"
LOG_FILE="${PROJECT_DIR}/logs/video2x_test_$(date +%Y%m%d_%H%M%S).log"

CONTAINER_INPUT="/input/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi"
CONTAINER_OUTPUT_DIR="/output/Season 7"
CONTAINER_TEMP="${CONTAINER_OUTPUT_DIR}/.tmp_S07E18 - Episode Title.mkv"

FFMPEG_VF="scale=w=1920:h=1080:force_original_aspect_ratio=decrease:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black"

mkdir -p "${OUTPUT_DIR}" "${PROJECT_DIR}/logs"

log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "${msg}" | tee -a "${LOG_FILE}"
}

# ── Help-only mode: print Video2X CLI reference ───────────────────────────

if [[ "${1:-}" == "--help-only" ]]; then
    echo "=== Video2X ${VIDEO2X_IMAGE} --help ==="
    docker run --rm "${VIDEO2X_IMAGE}" --help 2>&1 || true
    exit 0
fi

# ── Sanity checks ─────────────────────────────────────────────────────────

log "=== Video2X Single-Episode Test ==="
log "Image: ${VIDEO2X_IMAGE}"
log "Input: ${INPUT_FILE}"
log "Output: ${OUTPUT_FILE}"
log "Log: ${LOG_FILE}"

if [[ ! -f "${INPUT_FILE}" ]]; then
    echo "ERROR: Input file not found: ${INPUT_FILE}" >&2
    exit 1
fi

# Check Docker image is available
if ! docker image inspect "${VIDEO2X_IMAGE}" >/dev/null 2>&1; then
    log "Pulling ${VIDEO2X_IMAGE} ..."
    docker pull "${VIDEO2X_IMAGE}"
fi

# Verify GPU is accessible in the container
log ""
log "-- Verifying GPU in container --"
docker run --rm \
    --gpus '"device=0"' \
    -e NVIDIA_VISIBLE_DEVICES=0 \
    -e NVIDIA_DRIVER_CAPABILITIES=video,compute,utility,graphics \
    "${VIDEO2X_IMAGE}" --version 2>&1 | tee -a "${LOG_FILE}" || true

log ""

# Skip if already done
if [[ -f "${OUTPUT_FILE}" && -s "${OUTPUT_FILE}" ]]; then
    log "Output already exists: ${OUTPUT_FILE}"
    log "Delete it to re-process. Exiting."
    exit 0
fi

[[ -f "${TEMP_FILE}" ]] && rm -f "${TEMP_FILE}"

START="${SECONDS}"

# ── Stage 1: Video2X 2x upscale ───────────────────────────────────────────

log "Stage 1: Video2X 2x Real-ESRGAN upscale (640x480 → 1280x960) ..."
log "         Model: realesr-animevideov3 (x2 variant available; realesrgan-plus only ships x4 in container)"
log "         Encoder: hevc_nvenc (temp file — re-encoded by Stage 2 anyway)"

docker run --rm \
    --gpus '"device=0"' \
    -e NVIDIA_VISIBLE_DEVICES=0 \
    -e NVIDIA_DRIVER_CAPABILITIES=video,compute,utility,graphics \
    --ipc=host \
    -v "/media/tv:/input:ro" \
    -v "${PROJECT_DIR}/output/Sample Programme:/output:rw" \
    "${VIDEO2X_IMAGE}" \
    -i "${CONTAINER_INPUT}" \
    -o "${CONTAINER_TEMP}" \
    -p realesrgan \
    --realesrgan-model realesr-animevideov3 \
    -s 2 \
    -d 0 \
    -c hevc_nvenc \
    -e "preset=p4" \
    -e "rc=constqp" \
    -e "qp=18" \
    2>&1 | tee -a "${LOG_FILE}"

if [[ ! -s "${TEMP_FILE}" ]]; then
    log "ERROR: Video2X produced no output — check the log above for details."
    log ""
    log "If the flags are wrong, run: bash scripts/test_single.sh --help-only"
    exit 1
fi

V2X_ELAPSED=$(( SECONDS - START ))
log "Stage 1 complete in ${V2X_ELAPSED}s — temp file: ${TEMP_FILE}"
log ""

# ── Stage 2: ffmpeg scale to 1920x1080 ───────────────────────────────────

log "Stage 2: ffmpeg scale to 1920x1080 (pillarbox for 4:3) ..."

FFMPEG_START="${SECONDS}"
ffmpeg -y \
    -i "${TEMP_FILE}" \
    -vf "${FFMPEG_VF}" \
    -c:v libx265 -crf 18 -preset slow \
    -tag:v hvc1 \
    -c:a copy \
    -movflags +faststart \
    "${OUTPUT_FILE}" \
    2>&1 | tee -a "${LOG_FILE}"

FFMPEG_ELAPSED=$(( SECONDS - FFMPEG_START ))
rm -f "${TEMP_FILE}"

TOTAL_ELAPSED=$(( SECONDS - START ))
log ""
log "=== Done ==="
log "Output: ${OUTPUT_FILE}"
log "Stage 1 (Video2X):  ${V2X_ELAPSED}s"
log "Stage 2 (ffmpeg):   ${FFMPEG_ELAPSED}s"
log "Total:              ${TOTAL_ELAPSED}s"
log ""
log "If quality/flags need adjustment, edit batch_upscale.sh before running the full batch."
