#!/usr/bin/env bash
# check_progress.sh — Show Video2X batch progress for Sample Programme
#
# Reports: done / remaining / errors (temp files) / ETA from log history
#
# Usage:
#   bash scripts/check_progress.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "${SCRIPT_DIR}")"

INPUT_BASE="/media/tv/Sample Programme"
OUTPUT_BASE="${PROJECT_DIR}/output/Sample Programme"
LOG_DIR="${PROJECT_DIR}/logs"

# ── Count source episodes ──────────────────────────────────────────────────

total_input=0
declare -A season_input
declare -A season_done

for s in 1 2 3 4 5 6 7 8; do
    season_dir="${INPUT_BASE}/Sample Programme Season ${s}"
    if [[ -d "${season_dir}" ]]; then
        n=$(find "${season_dir}" -maxdepth 1 -name "*.avi" | wc -l)
        season_input[$s]="${n}"
        (( total_input += n )) || true
    else
        season_input[$s]=0
    fi
done

# ── Count output episodes ──────────────────────────────────────────────────

total_done=0
total_temp=0

for s in 1 2 3 4 5 6 7 8; do
    out_dir="${OUTPUT_BASE}/Season ${s}"
    if [[ -d "${out_dir}" ]]; then
        n_done=$(find "${out_dir}" -maxdepth 1 -name "S*.mkv" ! -name ".tmp_*" -size +0c | wc -l)
        n_temp=$(find "${out_dir}" -maxdepth 1 -name ".tmp_*.mkv" | wc -l)
        season_done[$s]="${n_done}"
        (( total_done += n_done )) || true
        (( total_temp += n_temp )) || true
    else
        season_done[$s]=0
    fi
done

total_remaining=$(( total_input - total_done ))

# ── ETA from log files ────────────────────────────────────────────────────

# Pull "DONE" lines to estimate average time per episode
avg_sec=0
n_samples=0

if [[ -d "${LOG_DIR}" ]]; then
    while IFS= read -r line; do
        # Line format: [timestamp] DONE  ... (Xh YYm ZZs) — avg ...
        if [[ "${line}" =~ \(([0-9]+)h\ ([0-9]+)m\ ([0-9]+)s\) ]]; then
            h="${BASH_REMATCH[1]}"
            m="${BASH_REMATCH[2]}"
            s_part="${BASH_REMATCH[3]}"
            ep_secs=$(( h*3600 + m*60 + s_part ))
            (( avg_sec += ep_secs )) || true
            (( n_samples++ )) || true
        fi
    done < <(grep -h "^.\[.*\] DONE" "${LOG_DIR}"/video2x_batch_*.log 2>/dev/null || true)
fi

# ── Format and print ──────────────────────────────────────────────────────

fmt_dur() {
    local secs="$1"
    if (( secs >= 3600 )); then
        printf '%dh %02dm' $(( secs/3600 )) $(( (secs%3600)/60 ))
    else
        printf '%dm %02ds' $(( secs/60 )) $(( secs%60 ))
    fi
}

pct=0
[[ ${total_input} -gt 0 ]] && pct=$(( total_done * 100 / total_input ))

# Progress bar (50 chars) — use printf %*s trick to avoid seq 1 0 edge case
bar_filled=$(( pct / 2 ))
bar_empty=$(( 50 - bar_filled ))
bar="$(printf '%*s' "${bar_filled}" '' | tr ' ' '#')$(printf '%*s' "${bar_empty}" '' | tr ' ' '-')"

echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║     Sample Programme — Video2X Upscale Progress  ║"
echo "╠══════════════════════════════════════════════════╣"
printf  "║  %-48s  ║\n" ""
printf  "║  [%-50s] %3d%%      ║\n" "${bar}" "${pct}"
printf  "║  %-48s  ║\n" ""
printf  "║  Done:       %-5d / %-5d episodes              ║\n" "${total_done}" "${total_input}"
printf  "║  Remaining:  %-5d                               ║\n" "${total_remaining}"

if [[ ${total_temp} -gt 0 ]]; then
printf  "║  In-progress: %-4d (temp files present)         ║\n" "${total_temp}"
fi

echo   "║                                                  ║"

# Per-season breakdown
echo   "║  Season breakdown:                               ║"
for s in 1 2 3 4 5 6 7 8; do
    in_n="${season_input[$s]:-0}"
    out_n="${season_done[$s]:-0}"
    if [[ ${in_n} -gt 0 ]]; then
        s_pct=$(( out_n * 100 / in_n ))
        printf  "║    Season %-2d: %2d/%-2d  (%3d%%)                     ║\n" \
            "${s}" "${out_n}" "${in_n}" "${s_pct}"
    fi
done

echo "║                                                  ║"

# ETA
if [[ ${n_samples} -gt 0 && ${total_remaining} -gt 0 ]]; then
    avg_per_ep=$(( avg_sec / n_samples ))
    eta_sec=$(( avg_per_ep * total_remaining ))
    printf "║  Avg per episode: %-5s                          ║\n" "$(fmt_dur "${avg_per_ep}")"
    printf "║  ETA remaining:   %-10s                     ║\n" "$(fmt_dur "${eta_sec}")"
elif [[ ${total_remaining} -eq 0 && ${total_done} -gt 0 ]]; then
    printf "║  %-48s  ║\n" "All episodes complete!"
elif [[ ${n_samples} -eq 0 && ${total_remaining} -gt 0 ]]; then
    printf "║  %-48s  ║\n" "No timing data yet (run test_single.sh first)"
fi

echo "║                                                  ║"

# Most recent log
if [[ -d "${LOG_DIR}" ]]; then
    latest_log=$(ls -t "${LOG_DIR}"/video2x_batch_*.log 2>/dev/null | head -1 || true)
    if [[ -n "${latest_log}" ]]; then
        printf "║  Latest log: %-37s  ║\n" "$(basename "${latest_log}")"
    fi
fi

echo "╚══════════════════════════════════════════════════╝"
echo ""
