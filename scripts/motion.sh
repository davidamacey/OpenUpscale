#!/usr/bin/env bash
# Motion handling: find out how frames were stored, and build the ffmpeg filter that restores them,
# which the runner applies.
# Sourced by openupscale.sh. Modes: progressive, ivtc (film with 3:2 pulldown),
# match (fields only shifted, e.g. PAL film) and bob (true interlaced, one frame per field).

# A window counts as combed when more than this share of its frames are, in percent.
COMBED_PERCENT=15
# The same for a file that says it is interlaced: there much of a drawn film stands still, and what moves is combed.
# Discs also say it of progressive film, which has next to no combed frames.
COMBED_PERCENT_IF_SAID=3
# Film is recognised when more than this share of 5-frame cycles repeat a frame, in percent.
CADENCE_PERCENT=60
# With fewer than this in one part of a film, that part is video: inverse telecine drops real pictures there.
VIDEO_PERCENT=20
IDET_FRAMES=300

# idet_counts <file> <start seconds> [filter before idet]  ->  "tff bff undetermined total"
idet_counts() {
    # The copy: in ffmpeg 6.1, which Ubuntu 24.04 has, idet right after fieldmatch crashes half of the time.
    local report
    report=$(ffmpeg -nostdin -hide_banner -ss "$2" -i "$1" -map 0:v:0 -frames:v "$IDET_FRAMES" \
        -vf "${3:+$3,copy,}idet" -an -sn -f null - 2>&1 | grep 'Multi frame detection' | tail -n 1)
    awk '{ sub(/.*detection:/, ""); gsub(/:/, ": "); for (i = 1; i < NF; i++) v[$i] = $(i + 1) }
        END { t = v["TFF:"] + 0; b = v["BFF:"] + 0; u = v["Undetermined:"] + 0
              printf "%d %d %d %d\n", t, b, u, t + b + v["Progressive:"] + u }' <<< "$report"
}

# idet_totals <file> [filter before idet]  ->  the counts of all samples together
idet_totals() {
    local start
    # Side by side: reading a place of the file is mostly waiting, and one ffmpeg does not fill the CPU.
    {
        for start in $(sample_starts "$1"); do
            idet_counts "$1" "$start" "${2:-}" &
        done
        wait
    } | awk '{ t += $1; b += $2; u += $3; n += $4 } END { printf "%d %d %d %d\n", t, b, u, n }'
}

# cadence <file> <field order>  ->  succeeds when matched fields show film's repeated frame.
# After fieldmatch, 3:2 pulldown repeats one frame at the same place in every 5 (the one decimate
# drops). signalstats' YDIF is each frame's difference from the one before; a cycle counts when
# that place differs less than half as much as the other four do on average.
cadence() {
    local start
    {
        for start in $(sample_starts "$1"); do
            ffmpeg -nostdin -v error -ss "$start" -i "$1" -map 0:v:0 -frames:v "$IDET_FRAMES" \
                -vf "fieldmatch=order=$2,signalstats,metadata=print:key=lavfi.signalstats.YDIF:file=-" \
                -an -sn -f null - \
                | awk -F= '/YDIF/ { v[n++] = $2 }
                    END { # the first frame has nothing before it, so cycles start at the second
                        for (i = 1; i + 4 < n; i += 5) for (k = 0; k < 5; k++) s[k] += v[i + k]
                        low = 0
                        for (k = 1; k < 5; k++) if (s[k] < s[low]) low = k
                        for (i = 1; i + 4 < n; i += 5) {
                            others = -v[i + low]
                            for (k = 0; k < 5; k++) others += v[i + k]
                            repeats += v[i + low] * 8 < others
                            cycles++
                        }
                        print repeats + 0, cycles + 0 }' &
        done
        wait
    } | awk -v need="$CADENCE_PERCENT" -v video="$VIDEO_PERCENT" '
        { r += $1; c += $2; if ($2 && $1 * 100 < $2 * video) other++ }
        END {
            if (!c || r * 100 <= c * need) exit 1
            if (other) print "note: parts of this file look like video, not film, and lose 1 picture in 5:" \
                " check them, or use --motion bob" > "/dev/stderr"
        }'
}

# Start times at five places of the file; just 0 for short files.
sample_starts() { # sample_starts <file>
    local duration
    duration=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$1")
    awk -v d="${duration:-0}" 'BEGIN { if (d + 0 < 60) print 0
        else printf "%.0f %.0f %.0f %.0f %.0f\n", d * 0.08, d * 0.29, d * 0.5, d * 0.71, d * 0.92 - 12 }'
}

# detect_motion <file>  ->  "<mode> <parity>"
detect_motion() {
    local t b u order tff bff decided seen left m_total parity=tff other=bff fps limit=$COMBED_PERCENT
    read -r tff bff u seen <<< "$(idet_totals "$1")"
    decided=$((seen - u))
    ((seen > 0)) || echo "note: no pictures where motion was looked for: check it, or set --motion" >&2
    ((bff > tff)) && parity=bff other=tff
    # Film in NTSC video is told by its repeated frames, not by combing: compression noise makes
    # idet call correctly matched fields combed, and can hide the combing before matching.
    fps=$(ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate -of default=nw=1:nk=1 "$1")
    if awk -v r="$fps" 'BEGIN { split(r, a, "/"); f = a[2] ? a[1] / a[2] : a[1]
        exit !(f > 29.9 && f < 30.1) }'; then
        for order in "$parity" "$other"; do
            if cadence "$1" "$order"; then
                echo "ivtc $order"
                return
            fi
        done
    fi
    # Frames idet cannot decide say nothing either way: the share is of those it can.
    # Real interlacing also has one order: detail that idet flags both ways is just detail.
    [[ $(ffprobe -v error -select_streams v:0 -show_entries stream=field_order -of default=nw=1:nk=1 "$1" | head -n 1) != [tb][tb] ]] || limit=$COMBED_PERCENT_IF_SAID
    local major=$((tff > bff ? tff : bff)) minor=$((tff > bff ? bff : tff))
    if ((decided == 0 || (tff + bff) * 100 <= decided * limit || major < 2 * minor)); then
        echo "progressive $parity"
        return
    fi
    # Combed. Fields that only need matching come out clean. Combing of either parity counts, since
    # matching interlaced fields can flip it, and so do frames idet cannot decide. Nor was matching the answer when
    # half of the combing is left.
    read -r t b u m_total <<< "$(idet_totals "$1" "fieldmatch=order=$parity")"
    left=$((t + b + u))
    # Without an answer nothing says that matching is enough.
    if ((m_total == 0 || left * 100 > m_total * COMBED_PERCENT || left * 2 > tff + bff)); then
        echo "bob $parity"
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

# motion_yield <mode>  ->  how many pictures the filter gives for each one it gets
motion_yield() {
    case $1 in
        ivtc) echo 4/5 ;;
        bob) echo 2 ;;
        *) echo 1 ;;
    esac
}
