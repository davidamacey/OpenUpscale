#!/usr/bin/env bash
# Motion handling: find out how frames were stored, and build the ffmpeg filter that restores them.
# Sourced by openupscale.sh. Modes: progressive, ivtc (film with 3:2 pulldown),
# match (fields only shifted, e.g. PAL film) and bob (true interlaced, one frame per field).

# A window counts as combed when more than this share of its frames are, in percent.
COMBED_PERCENT=15
IDET_FRAMES=300

# idet_counts <file> <start seconds> [filter before idet]  ->  "tff bff total"
idet_counts() {
    local report
    report=$(ffmpeg -nostdin -hide_banner -ss "$2" -i "$1" -map 0:v:0 -frames:v "$IDET_FRAMES" \
        -vf "${3:+$3,}idet" -an -sn -f null - 2>&1 | grep 'Multi frame detection' | tail -n 1)
    awk '{ sub(/.*detection:/, ""); gsub(/:/, ": "); for (i = 1; i < NF; i++) v[$i] = $(i + 1) }
        END { t = v["TFF:"] + 0; b = v["BFF:"] + 0
              printf "%d %d %d\n", t, b, t + b + v["Progressive:"] + v["Undetermined:"] }' <<< "$report"
}

# Start times at 8, 50 and 92 percent of the file; just 0 for short files.
sample_starts() { # sample_starts <file>
    local duration
    duration=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$1")
    awk -v d="${duration:-0}" 'BEGIN { if (d + 0 < 60) print 0
        else printf "%.0f %.0f %.0f\n", d * 0.08, d * 0.5, d * 0.92 - 12 }'
}

# detect_motion <file>  ->  "<mode> <parity>"
detect_motion() {
    local start t b n tff=0 bff=0 total=0 m_comb=0 m_total=0 parity=tff fps
    for start in $(sample_starts "$1"); do
        read -r t b n <<< "$(idet_counts "$1" "$start")"
        tff=$((tff + t)) bff=$((bff + b)) total=$((total + n))
    done
    ((bff > tff)) && parity=bff
    if ((total == 0 || (tff + bff) * 100 <= total * COMBED_PERCENT)); then
        echo "progressive $parity"
        return
    fi
    # Combed. If matching fields back together removes the combing, the pictures were never interlaced.
    for start in $(sample_starts "$1"); do
        read -r t b n <<< "$(idet_counts "$1" "$start" "fieldmatch=order=$parity")"
        m_comb=$((m_comb + t + b)) m_total=$((m_total + n))
    done
    if ((m_comb * 100 > m_total * COMBED_PERCENT)); then
        echo "bob $parity"
        return
    fi
    fps=$(ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate -of default=nw=1:nk=1 "$1")
    if awk -F/ -v r="$fps" 'BEGIN { split(r, a, "/"); f = a[2] ? a[1] / a[2] : a[1]
        exit !(f > 29.9 && f < 30.1) }'; then
        echo "ivtc $parity"
    else
        echo "match $parity"
    fi
}

# motion_filter <mode> <parity>  ->  ffmpeg -vf value, empty for progressive
motion_filter() {
    # Leftover combed frames after matching are deinterlaced one by one.
    local match="fieldmatch=order=$2,bwdif=mode=send_frame:parity=$2:deint=interlaced"
    case $1 in
        progressive) ;;
        ivtc) echo "$match,decimate" ;;
        match) echo "$match" ;;
        bob) echo "bwdif=mode=send_field:parity=$2:deint=all" ;;
        *) return 1 ;;
    esac
}
