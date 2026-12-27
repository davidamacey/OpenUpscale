#!/usr/bin/env bash
# Blind comparison of engines on the same excerpt. Sourced by openupscale.sh.
# Uses its globals (out_dir, height, start, seconds, models, model, length).

# cmd_compare <file>: writes A.mkv, B.mkv, ... (or .mp4), sheet.png and key.csv (open key.csv last).
cmd_compare() {
    # Set by openupscale.sh.
    : "${models:?}" "${out_dir:?}" "${height:?}" "${seconds:?}" "${start:?}" "${dry_run:?}" "${isolated_status:?}"
    local input=$1 dir list labels=(A B C D E F) i=0 m out began inputs=() graph="" middle
    [[ -f $input ]] || die "compare needs one video file"
    require_video "$input"
    check_output_dir "$input"
    require_small "$input"
    IFS=, read -r -a list <<< "$models"
    ((${#list[@]} >= 2 && ${#list[@]} <= ${#labels[@]})) || die "--models needs 2 to 6 names"
    for m in "${list[@]}"; do check_model "$m"; done
    mapfile -t list < <(printf '%s\n' "${list[@]}" | shuf)
    dir="$out_dir/compare/$(basename "${input%.*}").${height}p.$(date +%Y%m%d-%H%M%S)"
    export length=$seconds blind=1
    place_excerpt "$input" "$seconds"
    if ((dry_run)); then
        echo "plan: compare ${#list[@]} engines on ${seconds}s from ${start}s of $input -> $dir"
        return 0
    fi
    mkdir -p "$dir"
    stop_on_signals
    echo "label,model,wall_seconds,bytes" > "$dir/key.csv"
    for m in "${list[@]}"; do
        out="$dir/${labels[i]}.${container:?}"
        export model=$m
        began=$(date +%s)
        # Engine names are kept out of the console so the review stays blind.
        upscale_isolated "$input" "$out" > "$dir/${labels[i]}.log" 2>&1
        ((isolated_status == 0)) || die "run failed, see $dir/${labels[i]}.log"
        echo "${labels[i]},$m,$(($(date +%s) - began)),$(stat -c %s "$out")" >> "$dir/key.csv"
        echo "finished ${labels[i]}"
        middle=${middle:-$(awk -v d="$(duration "$out")" 'BEGIN { print d / 2 }')}
        inputs+=(-ss "$middle" -i "$out")
        graph+="[$i:v]"
        i=$((i + 1))
    done
    ffmpeg -nostdin -v error -y "${inputs[@]}" -filter_complex "${graph}hstack=inputs=$i" \
        -frames:v 1 "$dir/sheet.png"
    echo "review $dir (sheet.png is left to right: ${labels[*]:0:i}), then open key.csv"
}
