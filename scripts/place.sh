#!/usr/bin/env bash
# Where a finished file goes, and what is checked before and after it is made: protected folders, names, one run
# per file, free disk space, lost pictures and streams. Sourced by openupscale.sh.

# Refuse a folder that is written to when it is inside a media folder named in .env.
outside_media() { # outside_media <what it is> <folder>
    local folder name media
    folder=$(realpath -m -- "$2")
    for name in MEDIA_TV MEDIA_MOVIES MEDIA_HOME MEDIA_PICTURES; do
        media=${!name:-$(env_value "$name")}
        [[ -n $media ]] || continue
        media=$(realpath -m -- "$(from_root "$media")")
        [[ $folder/ != "$media"/* ]] || die "$1 must not be inside a media folder ($name in .env): $media"
    done
}

# Uploads are deleted some time after their last use, so nothing else may be among them.
check_upload_dir() {
    local results
    outside_media UPLOAD_DIR "${upload_dir:?}"
    results=${OUTPUT_DIR:-$(env_value OUTPUT_DIR)}
    results=$(realpath -m -- "$(from_root "${results:-output}")")
    [[ $(realpath -m -- "$upload_dir")/ != "$results"/* && $results/ != "$(realpath -m -- "$upload_dir")"/* ]] \
        || die "UPLOAD_DIR and OUTPUT_DIR must not be inside each other: $results"
}

# Refuse to write into a media library: the folder being read, or a media folder.
check_output_dir() { # check_output_dir <input>
    local src out
    src=$(realpath -- "$1")
    out=$(realpath -m -- "${out_dir:?}")
    if [[ -f $src ]]; then
        [[ $out != "$(dirname "$src")" ]] || die "output folder must not be the folder of the source: $out"
    else
        [[ $out/ != "$src"/* ]] || die "output folder must not be inside the source folder: $src"
    fi
    outside_media "output folder" "$out"
    outside_media ENGINE_CACHE_DIR "${engine_cache:?}"
}

# Sets files: every video or photo below a folder. Hidden files and folders are left out, as in the web app: "._" files
# are macOS metadata with a video's extension.
find_files() { # find_files <folder> <pattern of their names> <what they are called>
    local found=() file other=0
    mapfile -d '' found < <(find -H "$1" -mindepth 1 -name '.*' -prune -o -xtype f -print0 | sort -z)
    files=()
    for file in "${found[@]}"; do
        if [[ ${file,,} =~ $2 ]]; then files+=("$file"); else other=$((other + 1)); fi
    done
    ((other == 0)) || echo "note: $other files that are not $3 are left out"
}

# Sets names: the result of each of files, below the output folder. Videos of one folder that differ only in their
# extension keep it, as in the web app, so that neither is taken for the other.
name_results() { # name_results <input>
    local file stem end=".${height:?}p.${container:?}"
    local -A shared=()
    names=()
    if [[ -f $1 ]]; then
        stem=${1##*/}
        names=("${stem%.*}$end")
        return
    fi
    for file in "${files[@]}"; do shared[${file%.*}]=$((${shared[${file%.*}]:-0} + 1)); done
    for file in "${files[@]}"; do
        stem=${file#"${1%/}"/}
        ((shared[${file%.*}] > 1)) || stem=${stem%.*}
        names+=("$stem$end")
    done
}

# How a file was made, kept in it as the name of its picture track: both containers can hold that.
record() { # record <source>
    printf 'OpenUpscale %s %sp %s %s-bit %s, audio %s, motion %s %s, shape %s, from %s bytes' \
        "${model:?}" "$height" "${codec:?}" "${bits:?}" "${quality:?}" "${audio:?}" "${motion:?}" "${parity:?}" \
        "${aspect:?}${clean:+, cleaned $clean}" "$(stat -L -c %s -- "$1")"
}

# The file is there already. Say so, and say when it is not what was asked for now.
report_existing() { # report_existing <source> <output>
    local old new
    new=$(record "$1")
    old=$(ffprobe -v error -select_streams v:0 -show_entries stream_tags -of default=nw=1:nk=0 "$2" \
        | sed -n 's/^TAG:handler_name=\(OpenUpscale .*\)/\1/Ip' | head -n 1)
    [[ -z $old || ${old##* from } == "${new##* from }" ]] \
        || die "$2 was made from another video: choose another -o for $1"
    echo "skip (already done): $2"
    [[ -z $old || $old == "$new" ]] || echo "note: it was made with other settings (${old% from *}): move it to make it again"
}

# Sets work: a folder beside the output that belongs to this run alone. Returns with claimed=0 when another run is
# making the same file. The lock ends with its processes, so what a killed run left behind is taken over.
claim_output() { # claim_output <output>
    local id
    id=$(basename "$1" | md5sum)
    work=$(dirname "$1")/.work.${id:0:12}
    mkdir -p "$work"
    exec {lock}> "$work/lock"
    claimed=0
    # The run that held the lock removes the folder at its end: then this lock is on nothing.
    if flock -n "$lock" && [[ $work/lock -ef /dev/fd/$lock ]]; then
        claimed=1
        find "$work" -mindepth 1 ! -name lock -delete
    fi
    # Used by openupscale.sh.
    : "$claimed"
}

duration() { # duration <file>  ->  seconds, or nothing when the file does not say
    ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$1" | grep -E '^[0-9.]+$' || true
}

# Put the excerpt inside the video: the usual start is past the end of a short one.
place_excerpt() { # place_excerpt <file> <seconds>
    local whole
    whole=$(duration "$1")
    whole=${whole%.*}
    [[ -n $whole ]] && ((start + $2 > whole)) || return 0
    if ((${start_given:?})); then
        ((start == 0 || start < whole)) || die "--start $start is past the end of the video ($whole s)"
    else
        start=$((whole > $2 ? (whole - $2) / 3 : 0))
    fi
}

# Refuse to begin what the disk cannot hold: the finished file, taken to be as large as the source, and the lossless
# one that some sources need before the model. With grain that was 0.56 of the plain pictures' size.
check_space() { # check_space <source> <lossless: 0 or 1>
    local seconds need free
    if (($2)); then
        seconds=$(duration "$1")
        ((${length:?} == 0)) || seconds=$length
        need=$(awk -v s="${seconds:-0}" -v w="$(probe "$1" width)" -v h="$(probe "$1" height)" \
            -v r="$(probe "$1" avg_frame_rate)" \
            'BEGIN { split(r, a, "/"); f = a[2] > 0 ? a[1] / a[2] : 0
                printf "%d\n", s * w * h * 1.5 * f * 0.6 / 1024 }')
    else
        need=0
    fi
    ((length > 0)) || need=$((need + $(stat -L -c %s -- "$1") / 1024))
    free=$(df -Pk -- "${work:?}" | awk 'NR == 2 { print $4 }')
    [[ ! $free =~ ^[0-9]+$ ]] || ((free > need)) \
        || die "not enough disk space: about $((need / 1048576 + 1)) GB needed, $((free / 1048576)) GB free in $(dirname "$work")"
}

# "<pictures> <seconds from the first to the last>"; the seconds are - for a file without times. Camcorders store the
# two fields of a picture in a packet each: then there are twice as many packets as the picture rate allows. A clip that
# was trimmed without encoding still has the pictures before the cut, marked D: no decoder shows them.
picture_span() { # picture_span <file>
    ffprobe -v error -select_streams v:0 -show_entries packet=pts_time,dts_time,flags -of csv=p=0 "$1" \
        | awk -F, -v rate="$(probe "$1" avg_frame_rate)" '$3 ~ /D/ { next } { n++; t = $1 != "N/A" ? $1 : $2
            if (t == "N/A" || t == "") next
            if (!seen++ || t + 0 < low) low = t + 0
            if (seen == 1 || t + 0 > high) high = t + 0 }
            END { split(rate, r, "/"); if (r[2] > 0 && n > 1.8 * ((high - low) * r[1] / r[2] + 1)) n /= 2
                if (seen) printf "%d %.3f\n", n, high - low; else printf "%d -\n", n }'
}

# The pictures a file really shows. MPEG-4 also has packets that only say that nothing changed. Nothing is printed when
# the decoder complains: then pictures are missing because of damage, and count as lost.
shown_pictures() { # shown_pictures <file>
    ffprobe -v error -threads 4 -select_streams v:0 -show_entries frame=pict_type -of csv=p=0 "$1" 2>&1 \
        | awk '/^[IPBS?]/ && length($0) < 4 { n++; next } NF { bad = 1 } END { if (!bad && n) print n }'
}

count_streams() { # count_streams <file> <a|s|t>
    ffprobe -v error -select_streams "$2" -show_entries stream=index -of default=nw=1:nk=1 "$1" | grep -c . || true
}

# Refuse a result that lost pictures, time, sound or subtitles: an engine or encoder can stop early and still exit 0.
check_result() { # check_result <source> <result> <pictures made of each one, such as 4/5>
    local want got long lasts kind shown
    read -r want long <<< "$(picture_span "$1")"
    want=$((want * $3))
    read -r got lasts <<< "$(picture_span "$2")"
    if ((got < want)); then
        # Seconds for an episode, so only when it matters.
        shown=$(shown_pictures "$1")
        [[ -z $shown ]] || ((shown * $3 >= want)) || want=$((shown * $3))
    fi
    ((got * 100 >= want * 98)) || die "output has $got of $want frames, not published"
    # upscale.py in the web app's worker looks for this line.
    ((got >= want)) || echo "note: $((want - got)) of $want pictures are missing"
    [[ $long == - || $lasts == - ]] \
        || awk -v a="$long" -v b="$lasts" 'BEGIN { d = a - b; if (d < 0) d = -d; exit !(d <= 2) }' \
        || die "output lasts $lasts s instead of $long s, not published"
    for kind in a s; do
        want=$(count_streams "$1" "$kind")
        got=$(count_streams "$2" "$kind")
        ((got == want)) || die "output has $got of $want $([[ $kind == a ]] && echo audio || echo subtitle) tracks, not published"
    done
}
