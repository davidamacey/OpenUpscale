#!/usr/bin/env bash
# batch_upscale.sh — Video2X 6.4.0 bulk upscaling for Sample Programme
#
# Pipeline per episode:
#   1. Video2X (Docker, Vulkan/ncnn, GPU 0): 2x Real-ESRGAN upscale (realesr-animevideov3)
#   2. ffmpeg (host): scale to 1920x1080 with black bars to preserve 4:3 AR
#
# Skips episodes where the final output file already exists.
# Logs all progress to logs/video2x_batch_<timestamp>.log
#
# Usage:
#   bash scripts/batch_upscale.sh            # process everything
#   bash scripts/batch_upscale.sh --dry-run  # show what would be done

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "${SCRIPT_DIR}")"

# ── Configuration ──────────────────────────────────────────────────────────

VIDEO2X_IMAGE="ghcr.io/k4yt3x/video2x:6.4.0"

# NAS input (read-only bind mount inside container)
INPUT_BASE="/media/tv/Sample Programme"
CONTAINER_INPUT_BASE="/input/Sample Programme"

# Output on NVMe — fast I/O
OUTPUT_BASE="${PROJECT_DIR}/output/Sample Programme"
CONTAINER_OUTPUT_BASE="/output"

LOG_DIR="${PROJECT_DIR}/logs"
LOG_FILE="${LOG_DIR}/video2x_batch_$(date +%Y%m%d_%H%M%S).log"

# Video2X flags — verified against: docker run --rm "${VIDEO2X_IMAGE}" --help
V2X_PROCESSOR="realesrgan"
# realesr-animevideov3: only model with an x2 param file in the container (~14 fps on A6000).
# realesrgan-plus ships x4 only (0.98 fps at 4x) — add realesrgan-plus-x2.{param,bin} to the
# container volume to switch back if higher live-action fidelity is needed.
V2X_MODEL="realesr-animevideov3"
V2X_SCALE=2                          # 2x: 640x480 → 1280x960
V2X_DEVICE=0                         # Vulkan device index 0 (RTX A6000 48GB)
V2X_CODEC="hevc_nvenc"               # GPU encoder for speed — Stage 2 re-encodes to final quality
# NVENC constqp mode: fast GPU encoding, preserves SR output quality for Stage 2 downscale
V2X_ENCODER_OPTS=(-e "preset=p4" -e "rc=constqp" -e "qp=18")

# ffmpeg post-scale: pad 4:3 upscale into 1920x1080 (pillarbox for 4:3 content)
FFMPEG_VF="scale=w=1920:h=1080:force_original_aspect_ratio=decrease:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black"

DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

# ── Helpers ────────────────────────────────────────────────────────────────

mkdir -p "${LOG_DIR}"

log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "${msg}" | tee -a "${LOG_FILE}"
}

# Strip scene-release junk from titles: ".DVD.XviD-GROUP", ".DVDRip.", etc.
strip_scene_junk() {
    local t="$1"
    # Truncate at the first occurrence of scene codec/source tags
    t="${t%%\.DVD*}"
    t="${t%%\.DVDRip*}"
    t="${t%%\.WEB*}"
    t="${t%%\.XviD*}"
    t="${t%%\.x264*}"
    t="${t%%\.x265*}"
    t="${t%%\.HDTV*}"
    t="${t%%\.BluRay*}"
    echo "${t}"
}

# Parse episode filename into SEASON, EP, TITLE globals.
# Handles all five Sample Programme naming conventions:
#   S1-3:  "Sample Programme - 101 - Pilot.avi"
#   S4,8:  "Sample Programme - 4x01 - Title.avi"  (S8 has .DVD.XviD junk in title)
#   S5:    "Sample Programme 5-01 Title.avi"
#   S6:    "Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi"
#   S7:    "S7E18 - Episode Title.avi"
parse_filename() {
    local filename="$1"
    SEASON="" EP="" TITLE=""

    # S1-3: "Sample Programme - 101 - Pilot.avi"  (season encoded as leading digit)
    if [[ "${filename}" =~ ^Home\ Improvement\ -\ ([0-9])([0-9]{2})\ -\ (.+)\.avi$ ]]; then
        SEASON="${BASH_REMATCH[1]}"
        EP="${BASH_REMATCH[2]}"
        TITLE="$(strip_scene_junk "${BASH_REMATCH[3]}")"
        return 0
    fi

    # S4, S8: "Sample Programme - 4x01 - Title.avi"
    # Also handles double-episodes: "Sample Programme - 4x22 & 23 - Title.avi" (use first ep number)
    if [[ "${filename}" =~ ^Home\ Improvement\ -\ ([0-9])x([0-9]{2})(\ \&\ [0-9]{2})?\ -\ (.+)\.avi$ ]]; then
        SEASON="${BASH_REMATCH[1]}"
        EP="${BASH_REMATCH[2]}"
        TITLE="$(strip_scene_junk "${BASH_REMATCH[4]}")"
        return 0
    fi

    # S5: "Sample Programme 5-01 Title.avi"  (no dash, space before title)
    if [[ "${filename}" =~ ^Home\ Improvement\ ([0-9])-([0-9]{2})\ (.+)\.avi$ ]]; then
        SEASON="${BASH_REMATCH[1]}"
        EP="${BASH_REMATCH[2]}"
        TITLE="$(strip_scene_junk "${BASH_REMATCH[3]}")"
        return 0
    fi

    # S6: "Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi"
    if [[ "${filename}" =~ ^Home\.Improvement\.S([0-9]{2})E([0-9]{2})\. ]]; then
        SEASON="$(( 10#${BASH_REMATCH[1]} ))"   # 06 → 6 (force decimal)
        EP="${BASH_REMATCH[2]}"
        TITLE=""
        return 0
    fi

    # S7: "S7E18 - Episode Title.avi"
    if [[ "${filename}" =~ ^S([0-9]+)E([0-9]{2})\ -\ (.+)\.avi$ ]]; then
        SEASON="${BASH_REMATCH[1]}"
        EP="${BASH_REMATCH[2]}"
        TITLE="${BASH_REMATCH[3]}"
        return 0
    fi

    return 1
}

# Build normalized output filename: S01E01 - Title.mkv
# Uses 10# prefix to avoid bash treating "08"/"09" as invalid octal.
build_output_name() {
    local season="$1" ep="$2" title="$3"
    local s_pad ep_pad
    printf -v s_pad  "%02d" "$(( 10#${season} ))"
    printf -v ep_pad "%02d" "$(( 10#${ep} ))"
    if [[ -n "${title}" ]]; then
        echo "S${s_pad}E${ep_pad} - ${title}.mkv"
    else
        echo "S${s_pad}E${ep_pad}.mkv"
    fi
}

format_duration() {
    local secs="$1"
    printf '%dh %02dm %02ds' $(( secs/3600 )) $(( (secs%3600)/60 )) $(( secs%60 ))
}

# ── Collect all episodes ────────────────────────────────────────────────────

TOTAL=0
ALL_INPUTS=()
ALL_SEASON_DIRS=()
ALL_OUTPUT_NAMES=()

for season_num in 1 2 3 4 5 6 7 8; do
    season_dir="${INPUT_BASE}/Sample Programme Season ${season_num}"
    [[ -d "${season_dir}" ]] || continue
    while IFS= read -r -d '' f; do
        filename="$(basename "${f}")"
        if parse_filename "${filename}"; then
            ALL_INPUTS+=("${f}")
            ALL_SEASON_DIRS+=("Season ${SEASON}")
            ALL_OUTPUT_NAMES+=("$(build_output_name "${SEASON}" "${EP}" "${TITLE}")")
            (( TOTAL++ )) || true
        else
            log "WARN: could not parse filename: ${filename}"
        fi
    done < <(find "${season_dir}" -maxdepth 1 -name "*.avi" -print0 | sort -z)
done

log "==== Video2X Batch — Sample Programme ===="
log "Found ${TOTAL} episodes across 8 seasons"
log "Output base: ${OUTPUT_BASE}"
[[ ${DRY_RUN} -eq 1 ]] && log "DRY-RUN mode — no processing will occur"
log ""

# ── Process ────────────────────────────────────────────────────────────────

DONE=0
SKIPPED=0
ERRORS=0
RUN_START="${SECONDS}"
EPISODE_TIMES=()

for i in "${!ALL_INPUTS[@]}"; do
    input_file="${ALL_INPUTS[$i]}"
    season_name="${ALL_SEASON_DIRS[$i]}"
    output_name="${ALL_OUTPUT_NAMES[$i]}"
    output_dir="${OUTPUT_BASE}/${season_name}"
    output_file="${output_dir}/${output_name}"
    temp_name=".tmp_${output_name}"
    temp_file="${output_dir}/${temp_name}"

    mkdir -p "${output_dir}"

    LABEL="[$(( i+1 ))/${TOTAL}] ${season_name}/${output_name}"

    # Skip if final output already exists and is non-empty
    if [[ -f "${output_file}" && -s "${output_file}" ]]; then
        log "SKIP  ${LABEL} (already done)"
        (( SKIPPED++ )) || true
        continue
    fi

    # Clean up any stale temp file from a previous interrupted run
    [[ -f "${temp_file}" ]] && rm -f "${temp_file}"

    log "START ${LABEL}"

    if [[ ${DRY_RUN} -eq 1 ]]; then
        log "  DRY-RUN: Video2X ${input_file}"
        log "  DRY-RUN: ffmpeg scale → ${output_file}"
        continue
    fi

    ep_start="${SECONDS}"

    # Relative path inside the container for input
    season_basename="Sample Programme Season ${season_name#Season }"
    container_input="${CONTAINER_INPUT_BASE}/${season_basename}/$(basename "${input_file}")"
    container_temp="${CONTAINER_OUTPUT_BASE}/${season_name}/${temp_name}"

    # Stage 1: Video2X 4x upscale
    v2x_status=0
    docker run --rm \
        --gpus '"device=0"' \
        -e NVIDIA_VISIBLE_DEVICES=0 \
        -e NVIDIA_DRIVER_CAPABILITIES=video,compute,utility,graphics \
        --ipc=host \
        -v "/media/tv:/input:ro" \
        -v "${OUTPUT_BASE}:/output:rw" \
        "${VIDEO2X_IMAGE}" \
        -i "${container_input}" \
        -o "${container_temp}" \
        -p "${V2X_PROCESSOR}" \
        --realesrgan-model "${V2X_MODEL}" \
        -s "${V2X_SCALE}" \
        -d "${V2X_DEVICE}" \
        -c "${V2X_CODEC}" \
        "${V2X_ENCODER_OPTS[@]}" \
        2>&1 | tee -a "${LOG_FILE}" || v2x_status="${PIPESTATUS[0]}"

    if [[ ${v2x_status} -ne 0 ]]; then
        log "ERROR ${LABEL}: Video2X failed (exit ${v2x_status})"
        rm -f "${temp_file}"
        (( ERRORS++ )) || true
        continue
    fi

    if [[ ! -s "${temp_file}" ]]; then
        log "ERROR ${LABEL}: Video2X produced no output"
        (( ERRORS++ )) || true
        continue
    fi

    # Stage 2: ffmpeg scale to 1920x1080 (add black bars, copy audio)
    ffmpeg_status=0
    ffmpeg -y \
        -i "${temp_file}" \
        -vf "${FFMPEG_VF}" \
        -c:v libx265 -crf 18 -preset slow \
        -tag:v hvc1 \
        -c:a copy \
        -movflags +faststart \
        "${output_file}" \
        2>&1 | tee -a "${LOG_FILE}" || ffmpeg_status="${PIPESTATUS[0]}"

    rm -f "${temp_file}"

    if [[ ${ffmpeg_status} -ne 0 ]]; then
        log "ERROR ${LABEL}: ffmpeg scale failed (exit ${ffmpeg_status})"
        rm -f "${output_file}"
        (( ERRORS++ )) || true
        continue
    fi

    ep_elapsed=$(( SECONDS - ep_start ))
    EPISODE_TIMES+=("${ep_elapsed}")
    (( DONE++ )) || true

    # ETA
    n_times="${#EPISODE_TIMES[@]}"
    sum=0; for t in "${EPISODE_TIMES[@]}"; do (( sum += t )) || true; done
    avg=$(( sum / n_times ))
    remaining=$(( TOTAL - DONE - SKIPPED - ERRORS ))
    eta_sec=$(( avg * remaining ))
    log "DONE  ${LABEL} ($(format_duration "${ep_elapsed}")) — avg ${avg}s/ep, ETA $(format_duration "${eta_sec}") for ${remaining} remaining"
done

# ── Summary ────────────────────────────────────────────────────────────────

ELAPSED=$(( SECONDS - RUN_START ))
log ""
log "==== Summary ===="
log "Total: ${TOTAL}  Done: ${DONE}  Skipped: ${SKIPPED}  Errors: ${ERRORS}"
log "Elapsed: $(format_duration "${ELAPSED}")"
log "Log: ${LOG_FILE}"

if [[ ${ERRORS} -gt 0 ]]; then
    log "WARN: ${ERRORS} episodes failed — check log for details"
    exit 1
fi
