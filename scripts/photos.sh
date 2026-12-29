#!/usr/bin/env bash
# `openupscale.sh photo`: what is asked for, and where the runner finds it. Sourced by openupscale.sh.
# Everything else is decided in runner/photo_batch.py.

# The extensions of photos/formats.py, with those that are refused by name.
PHOTO_RE='\.(jpg|jpeg|jpe|jfif|png|tif|tiff|webp|avif|heic|heif|hif'
PHOTO_RE+='|dng|cr2|cr3|nef|nrw|arw|raf|orf|rw2|pef|srw|gif|jxl)$'

# cmd_photo [option]... <file or folder>...
cmd_photo() {
    : "${runner_mode:?}" "${runner_image:?}" "${model_store:?}" "${VIDEO_RE:?}"
    local inputs=() input files names=() shown=() options=() scale=2 engine="" status=0 claimed=0 lock=""
    while (($#)); do
        case $1 in
            -o | --gpu | --scale | --engine | --clean | --format | --quality)
                (($# >= 2)) || die "$1 needs a value"
                case $1 in
                    -o) out_dir=$2 ;;
                    --gpu) gpu=$2 ;;
                    --scale) scale=$2 ;;
                    --engine) engine=$2 ;;
                    *) options+=("$1=$2") ;;
                esac
                shift 2
                ;;
            --no-location)
                options+=("$1")
                shift
                ;;
            --dry-run)
                options+=("$1") dry_run=1
                shift
                ;;
            -*) die "unknown option: $1 (see ./openupscale.sh help photo)" ;;
            *)
                inputs+=("$(realpath -ms -- "$1")")
                shift
                ;;
        esac
    done
    ((${#inputs[@]})) || die "photo needs a file or folder (see ./openupscale.sh help photo)"
    check_photo_options
    options+=("--scale=$scale" ${engine:+"--engine=$engine"})
    out_dir=$(realpath -ms -- "$out_dir")
    export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=$gpu

    for input in "${inputs[@]}"; do
        [[ -e $input ]] || die "no such file or folder: $input"
        [[ -d $input || ! ${input,,} =~ $VIDEO_RE ]] || die "$input is a video: use ./openupscale.sh upscale"
        check_output_dir "$input"
        if [[ -d $input ]]; then find_files "$input" "$PHOTO_RE" photos; else files=("$input"); fi
        for file in "${files[@]}"; do
            shown+=("$file")
            if [[ -d $input ]]; then names+=("${file#"${input%/}"/}"); else names+=("${file##*/}"); fi
        done
    done
    ((${#shown[@]})) || die "no photos in ${inputs[*]} (for videos: ./openupscale.sh upscale)"
    if [[ $runner_mode != local ]]; then
        need docker
        has_image "$runner_image" || die "no $runner_image image: run ./setup-openupscale.sh"
    fi

    if ((dry_run)); then
        work=$(mktemp -d)
    else
        mkdir -p "$out_dir"
        # Two runs may write to one folder: a result never replaces another. The same run twice may not.
        claim_output "$out_dir/$(printf '%s\n' "${inputs[@]}" "$scale" "$engine" "${options[@]}" | md5sum)"
        ((claimed)) || die "another run is doing the same"
    fi
    trap 'rm -rf -- "$work"' EXIT
    stop_on_signals
    # In a subshell, as in upscale_isolated: after || bash would ignore every failure inside.
    set +e
    (
        set -e
        run_photos
    )
    status=$?
    set -e
    rm -rf -- "$work"
    trap - EXIT
    ((dry_run)) || exec {lock}>&-
    return "$status"
}

check_photo_options() {
    local option
    [[ $gpu =~ ^[0-9]+$ ]] || die "--gpu must be a GPU number, as nvidia-smi lists them"
    [[ $scale =~ ^[24]$ ]] || die "--scale must be 2 or 4"
    [[ $engine =~ ^[a-z0-9-]*$ ]] || die "unknown model: $engine"
    [[ -z $engine ]] || is_photo_model "$engine" || die "not a model for photos: $engine"
    for option in "${options[@]}"; do
        case $option in
            --clean=*) [[ $option =~ =(jpeg|noise)$ ]] || die "--clean must be jpeg or noise" ;;
            --format=*) [[ $option =~ =(same|jpeg|png|tiff)$ ]] || die "--format must be same, jpeg, png or tiff" ;;
            --quality=*) [[ $option =~ =([1-9][0-9]?|100)$ ]] || die "--quality must be 1 to 100" ;;
        esac
    done
}

# is_photo_model <name>: one that enlarges photos, of the catalogue or of the owner's.
is_photo_model() {
    if has_own_model "$1"; then
        own_model_is_for photo "$1"
        return
    fi
    awk -F '\t' -v name="$1" '
        NR == 1 { sub(/^# /, ""); for (i = 1; i <= NF; i++) column[$i] = i }
        $column["id"] == name && $column["step"] == "upscale" && $column["media"] ~ /photo/ { found = 1 }
        END { exit !found }' "$ROOT/models/engines.tsv"
}

# run_photos: with the names of cmd_photo. All photos in one start of the runner, which keeps the model loaded.
run_photos() {
    local real=() i list=$work/photos.list
    # Links are followed here, since what they point to may be nowhere in the container.
    mapfile -d '' real < <(printf '%s\0' "${shown[@]}" | xargs -0 realpath -mz --)
    options+=("--version=$(cat "$ROOT/VERSION" 2> /dev/null || echo unknown)")
    if [[ $runner_mode == local ]]; then
        for i in "${!real[@]}"; do printf '%s\0' "${real[i]}" "${names[i]}" "${shown[i]}"; done > "$list"
        python3 "$ROOT/runner/upscale_photos.py" --models "$model_store" --work "$work" --list "$list" \
            --output "$out_dir" "${options[@]}"
        return
    fi
    local mounts=() groups=() group folders=() folder n inside=/output/${work##*/}
    for input in "${inputs[@]}"; do [[ ! -d $input ]] || folders+=("$(realpath -- "$input")"); done
    for i in "${!real[@]}"; do
        folder=""
        for n in "${!folders[@]}"; do
            [[ ${real[i]} != "${folders[n]%/}"/* ]] || { folder=${folders[n]%/} && break; }
        done
        if [[ -z $folder ]]; then
            folder=${real[i]%/*} n=${#folders[@]}
            folders+=("$folder")
        fi
        printf '%s\0' "/source/$n${real[i]#"$folder"}" "${names[i]}" "${shown[i]}"
    done > "$list"
    for n in "${!folders[@]}"; do mount_path "${folders[n]:-/}" "/source/$n" readonly; done
    # The files may be readable only through one of this user's other groups.
    for group in $(id -G); do groups+=(--group-add "$group"); done
    if ((dry_run)); then
        inside=/work
        mount_path "$work" "$inside"
        [[ ! -d $out_dir ]] || mount_path "$out_dir" /output readonly
    else
        mount_path "$out_dir" /output
    fi
    [[ ! -d $model_store ]] || mount_path "$model_store" /models readonly
    mount_path "$ROOT/models/engines.tsv" /catalogue.tsv readonly
    docker run --rm --gpus "device=$gpu" --network none --user "$(id -u):$(id -g)" "${groups[@]}" "${mounts[@]}" \
        --entrypoint python "$runner_image" /app/upscale_photos.py --models /models --catalogue /catalogue.tsv \
        --work "$inside" --list "$inside/photos.list" --output /output "${options[@]}"
}

# For doctor: the image can read photos and write their metadata. One from before 0.3.0 cannot.
check_photo_tools() {
    command -v docker > /dev/null && has_image "${runner_image:?}" || return 0
    if docker run --rm --network none --entrypoint sh "$runner_image" -c \
        'test -f /app/upscale_photos.py && exiftool -ver && python -c "import pillow_heif, pyvips"' > /dev/null 2>&1; then
        ok "the model runner image can do photos"
    else
        bad "the model runner image cannot do photos" "./setup-openupscale.sh"
    fi
}
