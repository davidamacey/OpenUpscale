#!/usr/bin/env bash
# Models that the owner adds. Sourced by openupscale.sh. They are in the model store, in own/.

own_model='own-[a-z0-9]+(-[a-z0-9]+)*'

has_own_model() { # has_own_model <name>
    [[ $1 =~ ^${own_model}$ && -f ${model_store:?}/own/$1.json && -f $model_store/own/$1.safetensors ]]
}

# own_model_is_for <video or photo> <name>: a record from before 0.3.0 names no medium, and is for videos.
own_model_is_for() {
    local about=$model_store/own/$2.json
    if grep -q '"media"' "$about"; then grep -zoqE "\"media\": \[[^]]*\"$1\"" "$about"; else [[ $1 == video ]]; fi
}

# cmd_add_model <file>: tried on a card in the runner, which keeps it only if it works.
cmd_add_model() {
    : "${runner_mode:?}" "${runner_image:?}" "${gpu:?}"
    local input=$1 folder=$model_store/own mounts=() given
    [[ -f $input ]] || die "no such file: $input"
    [[ ${input,,} == *.safetensors ]] || die "only .safetensors files are taken: other formats can run code when opened"
    [[ -n ${own_name:-} && -n ${own_licence:-} && -n ${own_source:-} ]] \
        || die "add-model needs --name, --licence and --source (see ./openupscale.sh help add-model)"
    ! cut -f 2 "$ROOT/models/engines.tsv" | grep -Fixq -- "$own_name" || die "$own_name is the name of a built-in model"
    [[ ${own_media:=video} =~ ^(video|photo|both)$ ]] || die "--media must be video, photo or both"
    given=("--name=$own_name" "--licence=$own_licence" "--source=$own_source" "--media=$own_media")
    mkdir -p "$folder"
    if [[ $runner_mode == local ]]; then
        python3 "$ROOT/runner/add_model.py" --input "$input" --store "$folder" "${given[@]}"
        return
    fi
    need docker
    has_image "$runner_image" || die "no $runner_image image: run ./setup-openupscale.sh (or scripts/build_runner.sh)"
    mount_path "$(realpath -- "$input")" /model.safetensors readonly
    mount_path "$folder" /own
    docker run --rm --gpus "device=$gpu" --network none --user "$(id -u):$(id -g)" "${mounts[@]}" \
        --entrypoint python "$runner_image" /app/add_model.py --input /model.safetensors --store /own "${given[@]}"
}
